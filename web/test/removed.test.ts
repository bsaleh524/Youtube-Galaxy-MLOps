// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { toGalaxy } from "../src/data";
import { clearSelection, selectCreator, setShowRemoved, type App } from "../src/main";
import { loadSettings, mountToggles } from "../src/ui/toggles";
import { CLUSTERS, NODES } from "./helpers";

function build(showRemoved: boolean) {
  document.body.innerHTML = '<div id="toggles"></div><div id="detail"></div><div id="tooltip"></div><div id="status"></div>';
  const g = toGalaxy("v1", { ...NODES, removed: [1] }, CLUSTERS); // row 1 (Beta) is removed
  const map = {
    setRemoved: vi.fn(),
    setFocus: vi.fn(),
    setLinks: vi.fn(),
    flyTo: vi.fn(),
    flyToPoint: vi.fn(),
    setMode: vi.fn(),
    setPerformance: vi.fn(),
    destroy: vi.fn(),
  };
  const settings = { mode: "2d" as const, performance: false, showRemoved };
  const app = {
    g,
    map,
    settings,
    selected: null,
    cluster: null,
    neighbours: null,
    legend: { showMembers: vi.fn(), showClusters: vi.fn(), setSizes: vi.fn() },
    loader: { details: () => new Promise(() => {}) },
  } as unknown as App;
  app.toggles = mountToggles(document.getElementById("toggles")!, settings, (s) => setShowRemoved(app, s.showRemoved));
  const button = () => document.querySelector<HTMLButtonElement>("#toggles button:nth-child(3)")!;
  return { app, map, button };
}

beforeEach(() => localStorage.clear());

describe("removed creators in the app", () => {
  it("selecting a removed creator while hidden turns the toggle on", () => {
    const { app, map, button } = build(false);
    expect(button().getAttribute("aria-pressed")).toBe("false");
    selectCreator(app, 1);
    expect(app.settings.showRemoved).toBe(true);
    expect(button().getAttribute("aria-pressed")).toBe("true");
    expect(loadSettings().showRemoved).toBe(true);
    expect(map.setRemoved).toHaveBeenCalledWith(true);
    expect(app.selected).toBe(1);
  });

  it("selecting a normal creator leaves the toggle alone", () => {
    const { app, button } = build(false);
    selectCreator(app, 0);
    expect(app.settings.showRemoved).toBe(false);
    expect(button().getAttribute("aria-pressed")).toBe("false");
  });

  it("turning the toggle off clears a selected removed creator", () => {
    const { app, button } = build(true);
    selectCreator(app, 1);
    button().click(); // off
    expect(app.settings.showRemoved).toBe(false);
    expect(app.selected).toBeNull();
  });

  it("turning it off keeps a selected normal creator", () => {
    const { app, button } = build(true);
    selectCreator(app, 0);
    button().click();
    expect(app.selected).toBe(0);
    clearSelection(app);
  });

  it("similar creators and their lines leave out removed creators while hidden", () => {
    const { app, map } = build(false);
    app.neighbours = { fandom_1: ["fandom_2", "fandom_3"] }; // fandom_2 (Beta) is removed
    selectCreator(app, 0);
    expect(map.setLinks).toHaveBeenLastCalledWith(0, [2]);
    const names = [...document.querySelectorAll("#detail .neighbours button")].map((b) => b.textContent);
    expect(names).toEqual(["Gamma"]);
    expect(app.settings.showRemoved).toBe(false);
  });

  it("similar creators include removed creators while shown", () => {
    const { app, map } = build(true);
    app.neighbours = { fandom_1: ["fandom_2", "fandom_3"] };
    selectCreator(app, 0);
    expect(map.setLinks).toHaveBeenLastCalledWith(0, [1, 2]);
    const names = [...document.querySelectorAll("#detail .neighbours button")].map((b) => b.textContent);
    expect(names).toEqual(["Beta", "Gamma"]);
  });
});
