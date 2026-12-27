/** Lowercase, strip accents, collapse anything that isn't a letter or digit into one space. */
export function fold(s: string): string {
  return s
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

export interface SearchHit {
  row: number;
  via: string | null; // the channel alias that matched, or null for a title match
}

/**
 * Search over positions in `titles` and channel aliases. Rank: exact → prefix → word prefix →
 * substring; ties go to the shorter name, then a title over an alias, then the lower position.
 * A row appears once, with its best hit.
 */
export function makeSearch(
  titles: string[],
  aliases: { row: number; name: string }[] = [],
): (query: string, limit?: number) => SearchHit[] {
  const names = [
    ...titles.map((t, row) => ({ row, via: null as string | null, folded: fold(t), kind: 0 })),
    ...aliases.map((a) => ({ row: a.row, via: a.name as string | null, folded: fold(a.name), kind: 1 })),
  ];
  return (query, limit = 10) => {
    const q = fold(query);
    if (!q) return [];
    const best = new Map<number, [number, number, number, number, string | null]>(); // rank, length, kind, row, via
    for (const n of names) {
      const at = n.folded.indexOf(q);
      if (at < 0) continue;
      const rank = n.folded === q ? 0 : at === 0 ? 1 : n.folded.includes(" " + q) ? 2 : 3;
      const hit: [number, number, number, number, string | null] = [rank, n.folded.length, n.kind, n.row, n.via];
      const prev = best.get(n.row);
      if (!prev || cmp(hit, prev) < 0) best.set(n.row, hit);
    }
    return [...best.values()]
      .sort(cmp)
      .slice(0, limit)
      .map((h) => ({ row: h[3], via: h[4] }));
  };
}

function cmp(a: [number, number, number, number, string | null], b: [number, number, number, number, string | null]) {
  return a[0] - b[0] || a[1] - b[1] || a[2] - b[2] || a[3] - b[3];
}
