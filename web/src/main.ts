import "./style.css";
import type { Focus } from "./colour";
import { askChat, chatUrl } from "./chat";
import { BASE } from "./config";
import { createLoader, DataError, loadChanges, loadGalaxy, loadManifest, type Galaxy, type Loader, type Manifest } from "./data";
import { formatHash, parseHash, type HashState } from "./hash";
import { createMap, type GalaxyMap } from "./map";
import { makeSearch } from "./search";
import { mountChatPanel } from "./ui/chat-panel";
import { renderChanges } from "./ui/changes";
import { renderDetail } from "./ui/detail";
import { renderFooter } from "./ui/footer";
import { renderLegend, type Legend } from "./ui/legend";
import { mountSearchBox } from "./ui/search-box";
import { loadSettings, mountToggles, saveSettings, type Settings } from "./ui/toggles";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

export interface App {
  g: Galaxy;
  manifest: Manifest;
  map: GalaxyMap;
  loader: Loader;
  neighbours: Record<string, string[]> | null;
  connections: Record<string, [string, 1 | 2 | 3][]> | null;
  selected: number | null;
  cluster: number | null;
  settings: Settings;
  legend: Legend | null;
  toggles: { sync(s: Settings): void } | null;
}

/** Is creator i drawn, listed and searchable right now? */
export const isVisible = (app: App, i: number) => app.settings.showRemoved || !app.g.removed.has(i);

function showTooltip(g: Galaxy, i: number | null, x: number, y: number) {
  const tip = $("tooltip");
  if (i === null) {
    tip.hidden = true;
    return;
  }
  tip.replaceChildren();
  const title = document.createElement("div");
  title.textContent = g.titles[i];
  const sub = document.createElement("div");
  sub.className = "sub";
  sub.textContent = g.clusters[g.cluster[i]].name;
  tip.append(title, sub);
  tip.style.left = `${x + 12}px`;
  tip.style.top = `${y + 12}px`;
  tip.hidden = false;
}

function setHash(s: HashState) {
  const h = formatHash(s);
  history.replaceState(null, "", h || location.pathname + location.search);
}

/** Visible neighbour positions of creator i (known ids only), or [] until neighbours.json has loaded.
 * Removed creators are left out while hidden: no lines to invisible points, no list entry that flips the toggle. */
function neighbourIdx(app: App, i: number): number[] {
  const ids = app.neighbours?.[app.g.ids[i]] ?? [];
  return ids
    .map((id) => app.g.index.get(id))
    .filter((j): j is number => j !== undefined && isVisible(app, j));
}

/** Visible connections of creator i as [position, level] (known ids only), or [] until connections.json has loaded. */
export function connectionLevels(app: App, i: number): [number, 1 | 2 | 3][] {
  const pairs = app.connections?.[app.g.ids[i]] ?? [];
  return pairs
    .map(([id, level]) => [app.g.index.get(id), level] as [number | undefined, 1 | 2 | 3])
    .filter((p): p is [number, 1 | 2 | 3] => p[0] !== undefined && isVisible(app, p[0]));
}

/** Just the positions, for the map highlight. */
export function connectionIdx(app: App, i: number): number[] {
  return connectionLevels(app, i).map(([j]) => j);
}

function showDetail(app: App, i: number | null) {
  const panel = $("detail");
  if (i === null) {
    panel.hidden = true;
    return;
  }
  const { g } = app;
  const info = g.clusters[g.cluster[i]];
  const id = g.ids[i];
  const neighbours = app.neighbours
    ? neighbourIdx(app, i).map((j) => ({ id: g.ids[j], title: g.titles[j] }))
    : null;
  const connections = app.connections
    ? connectionLevels(app, i).map(([j, level]) => ({ id: g.ids[j], title: g.titles[j], level }))
    : null;
  const draw = (detail: Parameters<typeof renderDetail>[1]["detail"]) =>
    renderDetail(panel, {
      id,
      title: g.titles[i],
      cluster: { name: info.name, colour: info.colour },
      detail,
      neighbours,
      connections,
      onSelect: (nid) => {
        const j = g.index.get(nid);
        if (j !== undefined) selectCreator(app, j);
      },
      onRetry: () => showDetail(app, i),
      onClose: () => clearSelection(app),
    });
  draw("loading");
  panel.hidden = false;
  app.loader.details(info.key).then(
    (d) => app.selected === i && draw(d[id] ?? null),
    () => app.selected === i && draw("error"),
  );
}

/** Apply a new "Removed creators" state: the map, the cluster list, and a selection that just became hidden. */
export function setShowRemoved(app: App, show: boolean) {
  app.settings = { ...app.settings, showRemoved: show };
  app.map.setRemoved(show);
  refreshLegend(app);
  if (!show && app.selected !== null && !isVisible(app, app.selected)) clearSelection(app);
  else if (app.cluster !== null) app.legend?.showMembers(app.cluster);
}

/** Cluster row sizes count only the creators currently visible. */
function refreshLegend(app: App) {
  const sizes = app.g.clusters.map(() => 0);
  app.g.cluster.forEach((k, i) => {
    if (isVisible(app, i)) sizes[k]++;
  });
  app.legend?.setSizes(sizes);
}

export function selectCreator(app: App, i: number, fly = true) {
  if (!isVisible(app, i)) {
    // Picking a hidden creator (search, a link, the chat) turns the toggle on first.
    saveSettings({ ...app.settings, showRemoved: true });
    app.toggles?.sync({ ...app.settings, showRemoved: true });
    setShowRemoved(app, true);
  }
  app.selected = i;
  app.cluster = null;
  const keep = neighbourIdx(app, i);
  const focus: Focus = { cluster: app.g.cluster[i], keep: [i, ...keep] };
  app.map.setFocus(focus);
  app.map.setLinks(i, keep);
  if (fly) app.map.flyTo(i);
  setHash({ creator: app.g.ids[i] });
  showDetail(app, i);
}

export function selectCluster(app: App, c: number) {
  const info = app.g.clusters[c];
  app.selected = null;
  app.cluster = c;
  app.map.setFocus({ cluster: c });
  app.map.setLinks(null, []);
  showDetail(app, null);
  app.legend?.showMembers(c);
  const mode3d = app.settings.mode === "3d";
  const centre = mode3d ? [info.cx3, info.cy3, info.cz3] : [info.cx2, info.cy2, 0];
  if (centre.every((v) => v !== null)) app.map.flyToPoint(centre as number[]);
  setHash({ cluster: info.key });
}

export function clearSelection(app: App) {
  app.selected = null;
  app.cluster = null;
  app.map.setFocus(null);
  app.map.setLinks(null, []);
  showDetail(app, null);
  app.legend?.showClusters();
  setHash({});
}

function applyHash(app: App) {
  const h = parseHash(location.hash);
  if (h.creator !== undefined) {
    const i = app.g.index.get(h.creator);
    if (i !== undefined) selectCreator(app, i);
  } else if (h.cluster !== undefined) {
    const c = app.g.clusters.findIndex((k) => k.key === h.cluster);
    if (c >= 0) selectCluster(app, c);
  }
}

function loadConnectionsLater(app: App) {
  const go = () =>
    app.loader.connections().then(
      (c) => {
        app.connections = c;
        if (app.selected !== null) showDetail(app, app.selected);
      },
      (e) => console.warn("connections couldn't load", e),
    );
  if ("requestIdleCallback" in window) window.requestIdleCallback(() => void go(), { timeout: 2000 });
  else setTimeout(() => void go(), 500);
}

function loadNeighboursLater(app: App) {
  const go = () =>
    app.loader.neighbors().then(
      (n) => {
        app.neighbours = n;
        if (app.selected !== null) selectCreator(app, app.selected, false);
      },
      (e) => console.warn("similar creators couldn't load", e),
    );
  if ("requestIdleCallback" in window) window.requestIdleCallback(() => void go(), { timeout: 2000 });
  else setTimeout(() => void go(), 500);
}

const isPhone = () => !(window.matchMedia?.("(min-width: 700px)").matches ?? true);

/** The chat side panel, only when a chat Worker is configured (manifest chat.url or VITE_CHAT_URL). */
function mountChat(app: App) {
  const url = chatUrl(app.manifest);
  if (!url) return;
  const slot = $("chat-slot");
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "toggle chat-toggle";
  btn.textContent = "Ask";
  btn.setAttribute("aria-controls", "chat-slot");
  const panel = mountChatPanel(
    slot,
    app.g,
    (q, forceTopic) => askChat(fetch, url, q, { forceTopic }),
    (i) => {
      selectCreator(app, i);
      if (isPhone()) setOpen(false); // the creator card needs the bottom of the screen
    },
  );
  const setOpen = (open: boolean) => {
    if (open) panel.open();
    else panel.close();
    btn.setAttribute("aria-expanded", String(open));
  };
  new MutationObserver(() => btn.setAttribute("aria-expanded", String(!slot.classList.contains("closed")))).observe(
    slot,
    { attributes: true, attributeFilter: ["class"] },
  );
  btn.addEventListener("click", () => setOpen(slot.classList.contains("closed")));
  slot.hidden = false;
  setOpen(!isPhone());
  $("toggles").prepend(btn);
}

/** The "Data changes" panel and its footer button; absent (and harmless) when changes.json is missing or invalid. */
async function mountChanges(app: App) {
  const entries = await loadChanges(fetch, BASE);
  if (!entries) return;
  const slot = $("changes-slot");
  const close = () => {
    slot.hidden = true;
  };
  const pick = (id: string) => {
    const i = app.g.index.get(id);
    if (i === undefined) return;
    selectCreator(app, i);
    if (isPhone()) close(); // the creator card needs the bottom of the screen
  };
  const open = () => {
    if (!slot.hidden) return close();
    renderChanges(slot, entries, pick, close);
    slot.hidden = false;
  };
  renderFooter($("footer"), app.manifest, open);
}

async function start() {
  const status = $("status");
  let g: Galaxy;
  let manifest: Manifest;
  try {
    manifest = await loadManifest(fetch, BASE);
    g = await loadGalaxy(fetch, BASE, manifest);
  } catch (e) {
    status.textContent = "The map couldn't load. Try refreshing.";
    if (!(e instanceof DataError)) throw e;
    console.error(e);
    return;
  }
  status.textContent = "";
  renderFooter($("footer"), manifest);
  const settings = loadSettings();
  const app = { g, manifest, neighbours: null, connections: null, selected: null, cluster: null, settings, legend: null, toggles: null } as unknown as App;
  app.loader = createLoader(fetch, BASE, manifest.version);
  app.map = createMap($<HTMLDivElement>("map"), g, {
    onHover: (i, x, y) => showTooltip(g, i, x, y),
    onClick: (i) => (i === null ? clearSelection(app) : selectCreator(app, i, false)),
  });

  const search = makeSearch(g.titles, g.aliases);
  // Filter before slicing, so hiding removed creators still leaves a full list.
  const visibleSearch = (q: string, limit = 10) => {
    const hits = search(q, g.titles.length).filter((h) => isVisible(app, h.row));
    return hits.slice(0, limit);
  };
  mountSearchBox($("search"), g, visibleSearch, (i) => selectCreator(app, i));
  const titleOf = (id: string) => {
    const i = g.index.get(id);
    return i === undefined ? undefined : g.titles[i];
  };
  let byCluster: number[][] | null = null; // creator positions per cluster, built on first use
  app.legend = renderLegend($("legend"), g.clusters, titleOf, (c) => selectCluster(app, c), {
    membersOf: (c) => {
      if (!byCluster) {
        byCluster = g.clusters.map(() => []);
        g.cluster.forEach((k, i) => byCluster![k]?.push(i));
      }
      return (byCluster[c] ?? []).filter((i) => isVisible(app, i));
    },
    titleAt: (i) => g.titles[i],
    onPickCreator: (i) => selectCreator(app, i),
    onBack: () => clearSelection(app),
  });

  const applySettings = (s: Settings) => {
    const removedChanged = s.showRemoved !== app.settings.showRemoved;
    app.settings = s;
    app.map.setMode(s.mode);
    app.map.setPerformance(s.performance);
    if (removedChanged) setShowRemoved(app, s.showRemoved);
    if (app.selected !== null) selectCreator(app, app.selected, false);
  };
  app.toggles = mountToggles($("toggles"), settings, applySettings);
  app.map.setRemoved(settings.showRemoved);
  refreshLegend(app);
  applySettings(settings);

  // Cluster list: open on wide screens, a toggle-able sheet on phones.
  const legend = $("legend");
  const legendBtn = document.createElement("button");
  legendBtn.type = "button";
  legendBtn.className = "toggle legend-toggle";
  legendBtn.textContent = "Clusters";
  legendBtn.setAttribute("aria-controls", "legend");
  const setLegend = (open: boolean) => {
    legend.classList.toggle("closed", !open);
    legendBtn.setAttribute("aria-expanded", String(open));
  };
  setLegend(window.matchMedia?.("(min-width: 700px)").matches ?? true);
  legendBtn.addEventListener("click", () => setLegend(legend.classList.contains("closed")));
  $("toggles").prepend(legendBtn);
  mountChat(app);
  void mountChanges(app);

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !(e.target instanceof HTMLInputElement)) clearSelection(app);
  });
  window.addEventListener("hashchange", () => applyHash(app));
  applyHash(app);
  loadNeighboursLater(app);
  loadConnectionsLater(app);
  (window as unknown as { galaxyApp: App }).galaxyApp = app; // handy for debugging in the console
}

// Only boot on the real page (tests import this file for selectCreator and friends).
if (document.getElementById("map")) void start();
