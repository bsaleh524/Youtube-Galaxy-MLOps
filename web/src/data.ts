// Loading the galaxy's static files: manifest (uncached pointer) → versioned data files.
// Creators are referenced by id everywhere; array positions are only used inside one loaded Galaxy.

export interface Attribution {
  source: string;
  source_url: string;
  license: string;
  license_url?: string;
  note: string;
}

export interface Manifest {
  version: string;
  built_at: string;
  creators: number;
  clusters: number;
  attribution: Attribution;
  chat?: { url: string }; // set when the chat Worker is deployed (WORKER_URL at build time)
}

export interface ChangeEntry {
  date: string; // YYYY-MM-DD, the Sunday the map was refreshed
  dump: string | null;
  first_import: boolean;
  added: { id: string; title: string }[];
  deleted: { id: string; title: string }[];
  updated: number;
}

export interface ClusterInfo {
  key: string;
  name: string;
  colour: string;
  size: number;
  leader_id: string | null;
  cx2: number | null;
  cy2: number | null;
  cx3: number | null;
  cy3: number | null;
  cz3: number | null;
}

export interface Channel {
  name: string;
  url: string;
  thumbnail: string | null;
  status: string;
}

export interface Detail {
  bio: string;
  source_url: string; // the archive link when wiki_status is "deleted"
  youtube_url: string | null;
  thumbnail: string | null;
  missing_from_wiki_since?: string;
  channels?: Channel[]; // missing in old builds
  wiki_status?: "live" | "deleted"; // missing in old builds: treat as live
  deleted_seen?: string; // YYYY-MM-DD
  hung_out?: Record<string, { page: string; url: string; text: string }[]>; // by other creator id; missing in old builds
}

export interface Galaxy {
  version: string;
  ids: string[];
  titles: string[];
  cluster: Uint16Array;
  pos2: Float32Array; // n*2
  pos3: Float32Array; // n*3
  clusters: ClusterInfo[];
  index: Map<string, number>;
  removed: Set<number>; // rows of creators removed from the wiki
  aliases: { row: number; name: string }[]; // channel names that also find a creator
}

export interface NodesJson {
  id: string[];
  title: string[];
  cluster: number[];
  x2: number[];
  y2: number[];
  x3: number[];
  y3: number[];
  z3: number[];
  removed?: number[]; // missing in old builds
  alias_row?: number[];
  alias?: string[];
}

export class DataError extends Error {
  readonly status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.name = "DataError";
    this.status = status;
  }
}

export function paths(base: string, version: string) {
  const dir = `${base}data/${version}/`;
  return {
    manifest: `${base}manifest.json`,
    nodes: `${dir}nodes.json`,
    clusters: `${dir}clusters.json`,
    neighbors: `${dir}neighbors.json`,
    connections: `${dir}connections.json`,
    details: (key: string) => `${dir}details/cluster_${key}.json`,
  };
}

async function getJson<T>(fetchFn: typeof fetch, url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetchFn(url, init);
  } catch (e) {
    throw new DataError(`could not fetch ${url}: ${(e as Error).message}`);
  }
  if (!res.ok) throw new DataError(`could not fetch ${url}: HTTP ${res.status}`, res.status);
  try {
    return (await res.json()) as T;
  } catch {
    throw new DataError(`${url} is not valid JSON`);
  }
}

export function loadManifest(fetchFn: typeof fetch, base: string): Promise<Manifest> {
  return getJson<Manifest>(fetchFn, paths(base, "").manifest, { cache: "no-store" });
}

export function toGalaxy(version: string, nodes: NodesJson, clusters: ClusterInfo[]): Galaxy {
  const n = nodes.id.length;
  for (const col of ["title", "cluster", "x2", "y2", "x3", "y3", "z3"] as const) {
    if (nodes[col]?.length !== n) throw new DataError(`nodes.json column "${col}" has the wrong length`);
  }
  const cluster = new Uint16Array(n);
  const pos2 = new Float32Array(n * 2);
  const pos3 = new Float32Array(n * 3);
  const index = new Map<string, number>();
  for (let i = 0; i < n; i++) {
    const c = nodes.cluster[i];
    if (!(c >= 0 && c < clusters.length)) throw new DataError(`creator ${nodes.id[i]} has unknown cluster ${c}`);
    cluster[i] = c;
    pos2[i * 2] = nodes.x2[i];
    pos2[i * 2 + 1] = nodes.y2[i];
    pos3[i * 3] = nodes.x3[i];
    pos3[i * 3 + 1] = nodes.y3[i];
    pos3[i * 3 + 2] = nodes.z3[i];
    index.set(nodes.id[i], i);
  }
  const aliasRows = nodes.alias_row ?? [];
  const aliasNames = nodes.alias ?? [];
  if (aliasRows.length !== aliasNames.length) throw new DataError('nodes.json "alias" columns have different lengths');
  const aliases = aliasRows.map((row, k) => ({ row, name: aliasNames[k] }));
  const removed = new Set(nodes.removed ?? []);
  return { version, ids: nodes.id, titles: nodes.title, cluster, pos2, pos3, clusters, index, removed, aliases };
}

export async function loadGalaxy(fetchFn: typeof fetch, base: string, manifest: Manifest): Promise<Galaxy> {
  const p = paths(base, manifest.version);
  const [nodes, clusters] = await Promise.all([
    getJson<NodesJson>(fetchFn, p.nodes),
    getJson<ClusterInfo[]>(fetchFn, p.clusters),
  ]);
  return toGalaxy(manifest.version, nodes, clusters);
}

export interface Loader {
  neighbors(): Promise<Record<string, string[]>>;
  connections(): Promise<Record<string, [string, 1 | 2 | 3][]>>; // {} when the build has no connections.json
  details(key: string): Promise<Record<string, Detail>>;
}

/** Memoised lazy loads; a failed load is forgotten so the next call retries. */
export function createLoader(fetchFn: typeof fetch, base: string, version: string): Loader {
  const p = paths(base, version);
  const cache = new Map<string, Promise<unknown>>();
  /** `recover` may turn an error into a value; the cached promise is the recovered one. */
  function once<T>(url: string, recover?: (e: unknown) => T): Promise<T> {
    let pr = cache.get(url) as Promise<T> | undefined;
    if (!pr) {
      pr = getJson<T>(fetchFn, url).catch((e) => {
        if (recover) return recover(e);
        throw e;
      });
      cache.set(url, pr);
      pr.catch(() => cache.delete(url));
    }
    return pr;
  }
  return {
    neighbors: () => once(p.neighbors),
    // A 404 (older build without the file) is memoised as {}; other failures are forgotten and retried.
    connections: () =>
      once<Record<string, [string, 1 | 2 | 3][]>>(p.connections, (e) => {
        if (e instanceof DataError && e.status === 404) return {};
        throw e;
      }),
    details: (key) => once(p.details(key)),
  };
}

/** The weekly "Data changes" history. It is optional: a missing or invalid file gives null, never an error. */
export async function loadChanges(fetchFn: typeof fetch, base: string): Promise<ChangeEntry[] | null> {
  try {
    const data = await getJson<unknown>(fetchFn, `${base}changes.json`, { cache: "no-store" });
    return Array.isArray(data) ? (data as ChangeEntry[]) : null;
  } catch {
    return null;
  }
}
