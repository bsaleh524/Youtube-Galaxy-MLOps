// Bingo card logic: the square pool, short shareable card codes, and a seeded deal.
// Pure functions only; the page (page.ts) and image (image.ts) build on these.

export type Pool = { regular: string[]; spicy: string[] };

/** 31 characters with no 0/O/1/I/L, so a code read off paper can't be misread. */
export const ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ";
export const CODE_LENGTH = 6;
export const FREE = "FREE";
const BASE = ALPHABET.length;
const SEEDS = Math.floor(BASE ** CODE_LENGTH / 2); // half the code space per spicy flag

/** One square per line; "#" lines are headings; squares after "## Spicy" are spicy. */
export function parsePool(text: string): Pool {
  const pool: Pool = { regular: [], spicy: [] };
  const seen = new Set<string>();
  let spicy = false;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith("#")) {
      spicy = line === "## Spicy";
      continue;
    }
    if (seen.has(line)) continue;
    seen.add(line);
    (spicy ? pool.spicy : pool.regular).push(line);
  }
  return pool;
}

export function encodeCode(seed: number, spicy: boolean): string {
  if (!Number.isInteger(seed) || seed < 0 || seed >= SEEDS) throw new RangeError(`seed out of range: ${seed}`);
  let value = seed * 2 + (spicy ? 1 : 0);
  let out = "";
  for (let i = 0; i < CODE_LENGTH; i++) {
    out = ALPHABET[value % BASE] + out;
    value = Math.floor(value / BASE);
  }
  return out;
}

export function decodeCode(raw: string): { seed: number; spicy: boolean } | null {
  const code = raw.trim().toUpperCase();
  if (code.length !== CODE_LENGTH) return null;
  let value = 0;
  for (const ch of code) {
    const digit = ALPHABET.indexOf(ch);
    if (digit < 0) return null;
    value = value * BASE + digit;
  }
  return { seed: Math.floor(value / 2), spicy: value % 2 === 1 };
}

export function newCode(spicy: boolean, random: () => number = Math.random): string {
  return encodeCode(Math.floor(random() * SEEDS) % SEEDS, spicy);
}

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** 25 cells in grid order; index 12 is FREE. Same pool + code → same card. */
export function dealCard(pool: Pool, code: string): string[] {
  const decoded = decodeCode(code);
  if (!decoded) throw new Error(`not a card code: ${code}`);
  const squares = decoded.spicy ? [...pool.regular, ...pool.spicy] : [...pool.regular];
  if (squares.length < 24) throw new Error(`need at least 24 squares, have ${squares.length}`);
  const rand = mulberry32(decoded.seed);
  for (let i = squares.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [squares[i], squares[j]] = [squares[j], squares[i]];
  }
  const picked = squares.slice(0, 24);
  return [...picked.slice(0, 12), FREE, ...picked.slice(12)];
}

const LINES: number[][] = [
  ...[0, 1, 2, 3, 4].map((r) => [0, 1, 2, 3, 4].map((c) => r * 5 + c)), // rows
  ...[0, 1, 2, 3, 4].map((c) => [0, 1, 2, 3, 4].map((r) => r * 5 + c)), // columns
  [0, 6, 12, 18, 24],
  [4, 8, 12, 16, 20],
];

/** Indices (sorted, each once) of every cell on a fully marked row, column or diagonal. */
export function winningCells(marked: boolean[]): number[] {
  const win = new Set<number>();
  for (const line of LINES) if (line.every((i) => marked[i])) line.forEach((i) => win.add(i));
  return [...win].sort((a, b) => a - b);
}
