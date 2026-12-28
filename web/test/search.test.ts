import { describe, expect, it } from "vitest";
import { fold, makeSearch } from "../src/search";

describe("fold", () => {
  it("strips accents, case and punctuation", () => {
    expect(fold("Pokémon  Go!")).toBe("pokemon go");
    expect(fold("  ")).toBe("");
  });
});

const rows = (hs: { row: number }[]) => hs.map((h) => h.row);

describe("makeSearch", () => {
  it("same-title creators both match", () => {
    const search = makeSearch(["Target", "TARGET", "Target3DGaming"]);
    const r = search("target");
    expect(new Set(r.slice(0, 2).map((h) => h.row))).toEqual(new Set([0, 1]));
    expect(r[2].row).toBe(2);
  });

  it("ranks a prefix match above a substring match", () => {
    expect(rows(makeSearch(["LS Mark", "Markiplier"])("mark"))).toEqual([1, 0]);
  });

  it("ranks a word prefix above a plain substring", () => {
    expect(rows(makeSearch(["Remarkable", "The Mark Show"])("mark"))).toEqual([1, 0]);
  });

  it("matches without accents", () => {
    expect(rows(makeSearch(["Pokémon Fan", "Other"])("pokemon"))).toEqual([0]);
  });

  it("respects the limit and ignores empty queries", () => {
    const search = makeSearch(Array.from({ length: 30 }, (_, i) => `Creator ${i}`));
    expect(search("creator").length).toBe(10);
    expect(search("creator", 3).length).toBe(3);
    expect(search("")).toEqual([]);
    expect(search("   ")).toEqual([]);
  });

  it("answers fast on 20,000 titles", () => {
    const titles = Array.from({ length: 20000 }, (_, i) => `Channel ${i} ${(i * 7919).toString(36)}`);
    const search = makeSearch(titles);
    const t = performance.now();
    search("channel 1999");
    expect(performance.now() - t).toBeLessThan(50);
  });
});

describe("makeSearch with channel aliases", () => {
  const titles = ["Alpha Show", "Beta", "Gamma"];

  it("finds a creator by an alias and says which one matched", () => {
    const search = makeSearch(titles, [{ row: 2, name: "Cold Ones" }]);
    expect(search("cold ones")).toEqual([{ row: 2, via: "Cold Ones" }]);
  });

  it("gives title hits via null", () => {
    expect(makeSearch(titles, [{ row: 2, name: "Cold Ones" }])("beta")).toEqual([{ row: 1, via: null }]);
  });

  it("lets the title win over an alias at equal rank", () => {
    const search = makeSearch(["Cold Ones", "Other"], [{ row: 0, name: "Cold Ones" }]);
    expect(search("cold ones")).toEqual([{ row: 0, via: null }]);
  });

  it("lists a row once, with its best-ranked hit", () => {
    const search = makeSearch(["The Big Mark", "Zed"], [
      { row: 0, name: "Mark Plays" },
      { row: 0, name: "Mark Too" },
    ]);
    expect(search("mark")).toEqual([{ row: 0, via: "Mark Too" }]);
  });

  it("ranks titles and aliases together", () => {
    const search = makeSearch(["Remarkable", "Zed"], [{ row: 1, name: "Mark Channel" }]);
    expect(search("mark")).toEqual([
      { row: 1, via: "Mark Channel" },
      { row: 0, via: null },
    ]);
  });
});
