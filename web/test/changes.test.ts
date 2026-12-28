// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest";
import { renderChanges, type ChangeEntry } from "../src/ui/changes";

const e = (over: Partial<ChangeEntry> = {}): ChangeEntry => ({
  date: "2026-11-29", dump: "d1", first_import: false, added: [], deleted: [], updated: 0, ...over,
});
const mk = (n: number, p = "a") => Array.from({ length: n }, (_, i) => ({ id: `fandom_${i}`, title: `${p}${i}` }));

function draw(entries: ChangeEntry[], onPick = vi.fn()) {
  const el = document.createElement("div");
  renderChanges(el, entries, onPick);
  return { el, onPick };
}

describe("changes panel", () => {
  it("shows the weekly summary copy", () => {
    const { el } = draw([e({ added: mk(2), deleted: mk(3, "d"), updated: 5 })]);
    expect(el.textContent).toContain("+2 added · −3 removed from the wiki · 5 updated");
  });

  it("says so on a quiet week", () => {
    const { el } = draw([e()]);
    expect(el.textContent).toContain("No data changes this week");
  });

  it("explains the first import", () => {
    const { el } = draw([e({ first_import: true, added: mk(1) })]);
    expect(el.textContent).toContain("Switched from the old scrape to the Wikitubia dump");
  });

  it("collapses lists longer than 20 behind show all", () => {
    const { el } = draw([e({ added: mk(25) })]);
    expect(el.querySelectorAll("li").length).toBe(20);
    const btn = Array.from(el.querySelectorAll("button")).find((b) => b.textContent?.startsWith("show all"))!;
    btn.click();
    expect(el.querySelectorAll("li").length).toBe(25);
  });

  it("a name click calls onPick(id)", () => {
    const { el, onPick } = draw([e({ added: mk(1) })]);
    (el.querySelector("li button") as HTMLButtonElement).click();
    expect(onPick).toHaveBeenCalledWith("fandom_0");
  });

  it("titles are text, never HTML", () => {
    const { el } = draw([e({ added: [{ id: "fandom_1", title: "<img src=x onerror=alert(1)>" }] })]);
    expect(el.querySelector("img")).toBeNull();
    expect(el.textContent).toContain("<img");
  });

  it("an empty history still renders", () => {
    const { el } = draw([]);
    expect(el.textContent).toContain("No data changes");
  });
});
