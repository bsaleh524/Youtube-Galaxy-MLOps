import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  ALPHABET,
  CODE_LENGTH,
  dealCard,
  decodeCode,
  encodeCode,
  newCode,
  parsePool,
  type Pool,
  winningCells,
} from "../src/bingo/card";

const MAX_SEED = Math.floor(31 ** 6 / 2) - 1;
const POOL: Pool = {
  regular: Array.from({ length: 30 }, (_, i) => `regular ${i}`),
  spicy: ["hot 1", "hot 2", "hot 3", "hot 4"],
};

describe("parsePool", () => {
  it("splits regular and spicy, skips headings and blanks, trims, handles CRLF, dedupes", () => {
    const text = "# A\r\n one \r\n\r\ntwo\none\n## Spicy\nhot\n";
    expect(parsePool(text)).toEqual({ regular: ["one", "two"], spicy: ["hot"] });
  });
});

describe("codes", () => {
  it("encode/decode round-trips seed and spicy flag", () => {
    for (const seed of [0, 1, 12345, 99999999, MAX_SEED]) {
      for (const spicy of [false, true]) {
        const code = encodeCode(seed, spicy);
        expect(code).toHaveLength(CODE_LENGTH);
        expect(decodeCode(code)).toEqual({ seed, spicy });
      }
    }
  });

  it("decodeCode accepts lowercase and spaces", () => {
    const code = encodeCode(4242, true);
    expect(decodeCode(` ${code.toLowerCase()} `)).toEqual(decodeCode(code));
  });

  it("decodeCode rejects bad codes", () => {
    for (const bad of ["", "ABC", "K7QX2M9", "K7QX0M", "K7QXIM", "K7QXLM", "K7QXOM"]) {
      expect(decodeCode(bad)).toBeNull();
    }
  });

  it("codes use only the alphabet and are 6 long", () => {
    for (let i = 0; i < 200; i++) {
      const code = newCode(i % 2 === 0);
      expect(code).toMatch(new RegExp(`^[${ALPHABET}]{6}$`));
      expect(decodeCode(code)?.spicy).toBe(i % 2 === 0);
    }
  });
});

describe("dealCard", () => {
  it("is deterministic and has FREE in the centre", () => {
    const code = encodeCode(777, false);
    const a = dealCard(POOL, code);
    expect(a).toEqual(dealCard(POOL, code));
    expect(a).toHaveLength(25);
    expect(a[12]).toBe("FREE");
  });

  it("picks 24 distinct squares from the regular pool for a non-spicy code", () => {
    const card = dealCard(POOL, encodeCode(31337, false));
    const squares = card.filter((_, i) => i !== 12);
    expect(new Set(squares).size).toBe(24);
    for (const s of squares) expect(POOL.regular).toContain(s);
  });

  it("can include spicy squares for spicy codes", () => {
    let seen = false;
    for (let seed = 0; seed < 50; seed++) {
      if (dealCard(POOL, encodeCode(seed, true)).some((s) => POOL.spicy.includes(s))) seen = true;
    }
    expect(seen).toBe(true);
  });

  it("throws when the pool is too small or the code is bad", () => {
    const small: Pool = { regular: ["a", "b"], spicy: [] };
    expect(() => dealCard(small, encodeCode(1, false))).toThrow();
    expect(() => dealCard(POOL, "nope")).toThrow();
  });
});

describe("squares.txt", () => {
  const text = readFileSync(fileURLToPath(new URL("../bingo/squares.txt", import.meta.url)), "utf8");
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith("#"));

  it("has >= 24 regular squares, 4 spicy, no duplicates, none over 90 chars", () => {
    const pool = parsePool(text);
    expect(pool.regular.length).toBeGreaterThanOrEqual(24);
    expect(pool.spicy).toHaveLength(4);
    expect(new Set(lines).size).toBe(lines.length);
    for (const l of lines) expect(l.length).toBeLessThanOrEqual(90);
  });
});

describe("winningCells", () => {
  const marks = (idx: number[]) => Array.from({ length: 25 }, (_, i) => idx.includes(i));
  it("no line, no winners", () => {
    expect(winningCells(marks([0, 1, 2, 3, 12]))).toEqual([]);
  });
  it("a row, a column and both diagonals win", () => {
    expect(winningCells(marks([5, 6, 7, 8, 9]))).toEqual([5, 6, 7, 8, 9]);
    expect(winningCells(marks([2, 7, 12, 17, 22]))).toEqual([2, 7, 12, 17, 22]);
    expect(winningCells(marks([0, 6, 12, 18, 24]))).toEqual([0, 6, 12, 18, 24]);
    expect(winningCells(marks([4, 8, 12, 16, 20]))).toEqual([4, 8, 12, 16, 20]);
  });
  it("two lines return every winning cell once, sorted", () => {
    expect(winningCells(marks([0, 1, 2, 3, 4, 5, 10, 15, 20]))).toEqual([0, 1, 2, 3, 4, 5, 10, 15, 20]);
  });
});
