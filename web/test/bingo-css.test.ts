import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, it } from "vitest";

const css = readFileSync(fileURLToPath(new URL("../src/bingo/bingo.css", import.meta.url)), "utf8");

it("grid cells never hide text that does not fit (long squares on phones)", () => {
  const rules = [...css.matchAll(/\.bingo-grid li\s*\{([^}]*)\}/g)].map((m) => m[1]);
  expect(rules.length).toBeGreaterThan(0);
  for (const body of rules) expect(body).not.toMatch(/overflow\s*:\s*hidden/);
});

it("cells may grow taller than wide, so a long square makes its row taller", () => {
  const base = css.match(/\.bingo-grid li\s*\{([^}]*)\}/)![1];
  expect(base).not.toMatch(/aspect-ratio/);
  expect(base).toMatch(/min-height/);
});

it("a winning line is gold even on marked cells (the win rule outranks the marked rule)", () => {
  // `.bingo-grid li.marked:not(.free)` has the specificity of two classes + an element; the gold rule must
  // name `li.marked.win` (or more) or marked cells in a winning line stay purple.
  expect(css).toMatch(/\.bingo-grid li\.marked\.win[^{]*\{[^}]*linear-gradient/);
});
