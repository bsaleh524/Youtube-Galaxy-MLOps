// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { toGalaxy } from "../src/data";
import { connectionIdx, connectionLevels, type App } from "../src/main";
import { CLUSTERS, NODES } from "./helpers";

function app(showRemoved = true): App {
  const g = toGalaxy("v1", { ...NODES, removed: [2] }, CLUSTERS);
  return {
    g,
    settings: { mode: "2d", performance: false, showRemoved },
    connections: { fandom_1: [["fandom_3", 3], ["nope", 2], ["fandom_2", 1]] },
  } as unknown as App;
}

describe("connection helpers", () => {
  it("carry levels, drop unknown ids and keep order", () => {
    expect(connectionLevels(app(), 0)).toEqual([[2, 3], [1, 1]]);
  });
  it("highlight gets plain positions", () => {
    expect(connectionIdx(app(), 0)).toEqual([2, 1]);
  });
  it("hides removed creators while the toggle is off", () => {
    expect(connectionIdx(app(false), 0)).toEqual([1]);
  });
  it("is empty before connections.json has loaded", () => {
    const a = app();
    a.connections = null;
    expect(connectionIdx(a, 0)).toEqual([]);
  });
});
