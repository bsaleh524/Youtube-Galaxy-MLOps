import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { parsePool } from "../src/bingo/card";
import { CELL_TEXT_WIDTH, FONT_PX, MAX_LINES, pngFileName, wrapText } from "../src/bingo/image";

const len = (s: string) => s.length;

describe("wrapText", () => {
  it("wraps on spaces within maxWidth", () => {
    expect(wrapText("a bb ccc dddd", 6, len)).toEqual(["a bb", "ccc", "dddd"]);
  });

  it("splits a word longer than maxWidth", () => {
    expect(wrapText("abcdefgh", 3, len)).toEqual(["abc", "def", "gh"]);
  });

  it("returns one line for short text", () => {
    expect(wrapText("FREE", 10, len)).toEqual(["FREE"]);
  });

  it("wraps the longest square in squares.txt to at most MAX_LINES at the PNG cell width", () => {
    const text = readFileSync(fileURLToPath(new URL("../bingo/squares.txt", import.meta.url)), "utf8");
    const pool = parsePool(text);
    const longest = [...pool.regular, ...pool.spicy].sort((a, b) => b.length - a.length)[0];
    const measure = (s: string) => s.length * 0.55 * FONT_PX; // rough average glyph width
    expect(wrapText(longest, CELL_TEXT_WIDTH, measure).length).toBeLessThanOrEqual(MAX_LINES);
  });
});

it("pngFileName", () => {
  expect(pngFileName("K7QX2M")).toBe("drama-bingo-K7QX2M.png");
});
