import type { Galaxy } from "./data";

/** Alpha for points outside the current focus. */
export const DIM_ALPHA = 40;

/** Alpha for removed creators when shown: about 40% of full. */
export const REMOVED_ALPHA = Math.round(255 * 0.4);

export interface Focus {
  cluster: number;
  keep?: number[];
}

export function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace("#", "");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as [number, number, number];
}

/**
 * n×4 RGBA bytes: cluster colour per node; with a focus, everything outside it is dimmed.
 * Removed creators are invisible (alpha 0) unless showRemoved, then faded; a kept (selected) one is bright.
 */
export function fillColours(g: Galaxy, focus: Focus | null, out?: Uint8Array, showRemoved = false): Uint8Array {
  const n = g.ids.length;
  const c = out ?? new Uint8Array(n * 4);
  const rgb = g.clusters.map((k) => hexToRgb(k.colour));
  for (let i = 0; i < n; i++) {
    const [r, gr, b] = rgb[g.cluster[i]];
    c[i * 4] = r;
    c[i * 4 + 1] = gr;
    c[i * 4 + 2] = b;
    let a = !focus || g.cluster[i] === focus.cluster ? 255 : DIM_ALPHA;
    if (g.removed.has(i)) a = showRemoved ? Math.min(a, REMOVED_ALPHA) : 0;
    c[i * 4 + 3] = a;
  }
  for (const i of focus?.keep ?? []) if (showRemoved || !g.removed.has(i)) c[i * 4 + 3] = 255;
  return c;
}
