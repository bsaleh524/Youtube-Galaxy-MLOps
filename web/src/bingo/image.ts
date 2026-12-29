// Download the card as a PNG drawn on a canvas (no library). wrapText is the testable part.
import { DISCLAIMER, TITLE } from "./page";

const WIDTH = 1500;
const HEIGHT = 1700;
const CELL = 270;
const GRID_LEFT = (WIDTH - CELL * 5) / 2;
const GRID_TOP = 190;
const PAD = 18;
export const CELL_TEXT_WIDTH = CELL - PAD * 2;
export const FONT_PX = 24;
const SMALL_FONT_PX = 20;
export const MAX_LINES = 6; // 6 lines × 24 px × 1.22 ≈ 176 px, inside the 234 px text box
const FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";

/** Greedy word wrap; a word wider than maxWidth is split by characters. */
export function wrapText(text: string, maxWidth: number, measure: (s: string) => number): string[] {
  const lines: string[] = [];
  let line = "";
  const pushWord = (word: string) => {
    const trial = line ? `${line} ${word}` : word;
    if (measure(trial) <= maxWidth) {
      line = trial;
      return;
    }
    if (line) lines.push(line);
    line = "";
    if (measure(word) <= maxWidth) {
      line = word;
      return;
    }
    let chunk = "";
    for (const ch of word) {
      if (chunk && measure(chunk + ch) > maxWidth) {
        lines.push(chunk);
        chunk = "";
      }
      chunk += ch;
    }
    line = chunk;
  };
  for (const word of text.split(/\s+/).filter(Boolean)) pushWord(word);
  if (line) lines.push(line);
  return lines;
}

export function pngFileName(code: string): string {
  return `drama-bingo-${code}.png`;
}

function drawCell(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, free: boolean) {
  ctx.strokeRect(x, y, CELL, CELL);
  let size = free ? 48 : FONT_PX;
  ctx.font = `${free ? "700" : "400"} ${size}px ${FONT}`;
  let lines = wrapText(text, CELL_TEXT_WIDTH, (s) => ctx.measureText(s).width);
  if (lines.length > MAX_LINES) {
    size = SMALL_FONT_PX;
    ctx.font = `400 ${size}px ${FONT}`;
    lines = wrapText(text, CELL_TEXT_WIDTH, (s) => ctx.measureText(s).width);
  }
  const lineHeight = size * 1.22;
  const top = y + CELL / 2 - (lines.length * lineHeight) / 2 + lineHeight / 2;
  lines.forEach((l, i) => ctx.fillText(l, x + CELL / 2, top + i * lineHeight));
}

export function downloadPng(code: string, squares: string[]): void {
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  ctx.fillStyle = "#000";
  ctx.strokeStyle = "#000";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = `700 64px ${FONT}`;
  ctx.fillText(TITLE, WIDTH / 2, 100);
  ctx.lineWidth = 3;
  squares.forEach((text, i) =>
    drawCell(ctx, text, GRID_LEFT + (i % 5) * CELL, GRID_TOP + Math.floor(i / 5) * CELL, i === 12),
  );
  ctx.font = `400 30px ui-monospace, Menlo, monospace`;
  ctx.fillText(`Card ${code} · spookypharaoh.com/bingo`, WIDTH / 2, GRID_TOP + CELL * 5 + 60);
  ctx.font = `400 24px ${FONT}`;
  ctx.fillText(DISCLAIMER, WIDTH / 2, GRID_TOP + CELL * 5 + 110);
  canvas.toBlob((blob) => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = pngFileName(code);
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }, "image/png");
}
