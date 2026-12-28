// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { loadSettings, mountToggles } from "../src/ui/toggles";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("toggles", () => {
  it("reports changes and remembers them", () => {
    const el = document.createElement("div");
    const onChange = vi.fn();
    mountToggles(el, { mode: "2d", performance: false, showRemoved: false }, onChange);
    const [mode] = Array.from(el.querySelectorAll("button"));
    mode.click();
    expect(onChange).toHaveBeenLastCalledWith({ mode: "3d", performance: false, showRemoved: false });
    expect(mode.getAttribute("aria-pressed")).toBe("true");
    expect(loadSettings()).toEqual({ mode: "3d", performance: false, showRemoved: false });
  });

  it("falls back to defaults when storage is unavailable", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(loadSettings()).toEqual({ mode: "2d", performance: false, showRemoved: false });
    const el = document.createElement("div");
    mountToggles(el, loadSettings(), () => {});
    expect(() => el.querySelectorAll("button")[1].click()).not.toThrow();
  });

  it("ignores junk in storage", () => {
    localStorage.setItem("galaxy.settings", "{not json");
    expect(loadSettings()).toEqual({ mode: "2d", performance: false, showRemoved: false });
  });

  it("has a Removed creators button, not pressed by default", () => {
    const el = document.createElement("div");
    mountToggles(el, loadSettings(), () => {});
    const b = Array.from(el.querySelectorAll("button")).find((x) => x.textContent === "Removed creators")!;
    expect(b.getAttribute("aria-pressed")).toBe("false");
    b.click();
    expect(b.getAttribute("aria-pressed")).toBe("true");
    expect(loadSettings().showRemoved).toBe(true);
  });

  it("loads old saved settings that lack showRemoved", () => {
    localStorage.setItem("galaxy.settings", JSON.stringify({ mode: "3d", performance: true }));
    expect(loadSettings()).toEqual({ mode: "3d", performance: true, showRemoved: false });
  });

  it("sync() updates the button states from new settings", () => {
    const el = document.createElement("div");
    const t = mountToggles(el, loadSettings(), () => {});
    t.sync({ mode: "2d", performance: false, showRemoved: true });
    const b = Array.from(el.querySelectorAll("button")).find((x) => x.textContent === "Removed creators")!;
    expect(b.getAttribute("aria-pressed")).toBe("true");
  });
});
