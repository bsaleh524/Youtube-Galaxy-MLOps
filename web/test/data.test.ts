import { describe, expect, it } from "vitest";
import { createLoader, DataError, loadGalaxy, loadManifest, paths, toGalaxy } from "../src/data";
import { CLUSTERS, fakeFetch, NODES } from "./helpers";

describe("paths", () => {
  it("puts data under data/<version>/ and the manifest at the base", () => {
    const p = paths("/galaxy/", "v1");
    expect(p.nodes).toBe("/galaxy/data/v1/nodes.json");
    expect(p.clusters).toBe("/galaxy/data/v1/clusters.json");
    expect(p.neighbors).toBe("/galaxy/data/v1/neighbors.json");
    expect(p.details("c071")).toBe("/galaxy/data/v1/details/cluster_c071.json");
    expect(p.manifest).toBe("/galaxy/manifest.json");
  });
});

describe("loadManifest", () => {
  it("asks for an uncached manifest", async () => {
    const { fn, calls } = fakeFetch({ "/galaxy/manifest.json": { version: "v1" } });
    const m = await loadManifest(fn, "/galaxy/");
    expect(m.version).toBe("v1");
    expect(calls[0].init?.cache).toBe("no-store");
  });

  it("rejects with a DataError naming the file on 404", async () => {
    const { fn } = fakeFetch({});
    await expect(loadManifest(fn, "/galaxy/")).rejects.toThrow(DataError);
    await expect(loadManifest(fn, "/galaxy/")).rejects.toThrow(/manifest\.json/);
  });
});

describe("toGalaxy", () => {
  it("packs columns into typed arrays and indexes ids", () => {
    const g = toGalaxy("v1", NODES, CLUSTERS);
    expect(g.pos2).toBeInstanceOf(Float32Array);
    expect(Array.from(g.pos2)).toEqual([0, 10, 1, 11, 2, 12]);
    expect(Array.from(g.pos3)).toEqual([0, 3, 6, 1, 4, 7, 2, 5, 8]);
    expect(g.cluster).toBeInstanceOf(Uint16Array);
    expect(Array.from(g.cluster)).toEqual([0, 1, 1]);
    expect(g.index.get("fandom_2")).toBe(1);
    expect(g.titles[2]).toBe("Gamma");
    expect(g.version).toBe("v1");
  });

  it("loads removed rows and aliases from nodes.json", () => {
    const g = toGalaxy("v1", { ...NODES, removed: [1], alias_row: [0, 2], alias: ["Old Alpha", "G2"] }, CLUSTERS);
    expect(g.removed).toEqual(new Set([1]));
    expect(g.aliases).toEqual([
      { row: 0, name: "Old Alpha" },
      { row: 2, name: "G2" },
    ]);
  });

  it("loads an old nodes.json without removed or alias as empty", () => {
    const g = toGalaxy("v1", NODES, CLUSTERS);
    expect(g.removed.size).toBe(0);
    expect(g.aliases).toEqual([]);
  });

  it("throws when a column has a different length", () => {
    expect(() => toGalaxy("v1", { ...NODES, y2: [1, 2] }, CLUSTERS)).toThrow(DataError);
  });

  it("throws when a cluster index is out of range", () => {
    expect(() => toGalaxy("v1", { ...NODES, cluster: [0, 1, 2] }, CLUSTERS)).toThrow(DataError);
  });
});

describe("loadGalaxy", () => {
  it("loads nodes and clusters from the manifest's version", async () => {
    const { fn, calls } = fakeFetch({ "/g/data/v1/nodes.json": NODES, "/g/data/v1/clusters.json": CLUSTERS });
    const g = await loadGalaxy(fn, "/g/", { version: "v1" } as never);
    expect(g.ids).toEqual(NODES.id);
    expect(calls.map((c) => c.url).sort()).toEqual(["/g/data/v1/clusters.json", "/g/data/v1/nodes.json"]);
  });
});

describe("createLoader", () => {
  it("fetches a cluster's details once", async () => {
    const { fn, calls } = fakeFetch({ "/g/data/v1/details/cluster_c001.json": { fandom_1: { bio: "hi" } } });
    const loader = createLoader(fn, "/g/", "v1");
    const a = await loader.details("c001");
    const b = await loader.details("c001");
    expect(a).toBe(b);
    expect(calls.length).toBe(1);
  });

  it("refetches after a failure", async () => {
    const routes: Record<string, unknown> = {};
    const { fn, calls } = fakeFetch(routes);
    const loader = createLoader(fn, "/g/", "v1");
    await expect(loader.neighbors()).rejects.toThrow(DataError);
    routes["/g/data/v1/neighbors.json"] = { fandom_1: ["fandom_2"] };
    expect(await loader.neighbors()).toEqual({ fandom_1: ["fandom_2"] });
    expect(calls.length).toBe(2);
  });

  it("loads connections.json lazily and treats 404 as empty", async () => {
    const { fn, calls } = fakeFetch({ "/g/data/v1/connections.json": { a: [["b", 2]] } });
    const loader = createLoader(fn, "/g/", "v1");
    expect(calls.length).toBe(0);
    expect(await loader.connections()).toEqual({ a: [["b", 2]] });
    await loader.connections();
    expect(calls.length).toBe(1);
    expect(paths("/g/", "v1").connections).toBe("/g/data/v1/connections.json");
    expect(await createLoader(fakeFetch({}).fn, "/g/", "v1").connections()).toEqual({});
    const bad = fakeFetch({ "/g/data/v1/connections.json": new TypeError("offline") });
    await expect(createLoader(bad.fn, "/g/", "v1").connections()).rejects.toThrow(DataError);
  });

  it("maps a 404 to {} for concurrent first calls and memoises it", async () => {
    const { fn, calls } = fakeFetch({});
    const loader = createLoader(fn, "/g/", "v1");
    const [a, b] = await Promise.all([loader.connections(), loader.connections()]);
    expect(a).toEqual({});
    expect(b).toEqual({});
    await loader.connections();
    expect(calls.length).toBe(1);
  });

  it("turns a network error into a DataError", async () => {
    const { fn } = fakeFetch({ "/g/data/v1/neighbors.json": new TypeError("offline") });
    await expect(createLoader(fn, "/g/", "v1").neighbors()).rejects.toThrow(DataError);
  });
});

describe("loadChanges", () => {
  it("returns the entries", async () => {
    const { loadChanges } = await import("../src/data");
    const { fn } = fakeFetch({ "/galaxy/changes.json": [{ date: "2026-11-29" }] });
    expect(await loadChanges(fn, "/galaxy/")).toEqual([{ date: "2026-11-29" }]);
  });
  it("is null on a 404, a network error or a non-array", async () => {
    const { loadChanges } = await import("../src/data");
    expect(await loadChanges(fakeFetch({}).fn, "/galaxy/")).toBeNull();
    expect(await loadChanges(fakeFetch({ "/galaxy/changes.json": new Error("x") }).fn, "/galaxy/")).toBeNull();
    expect(await loadChanges(fakeFetch({ "/galaxy/changes.json": { a: 1 } }).fn, "/galaxy/")).toBeNull();
  });
});
