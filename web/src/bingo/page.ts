// The bingo page: renders a card, deals new ones, and keeps ?card=<code> in the address bar.
import { dealCard, decodeCode, newCode, type Pool } from "./card";

export const TITLE = "2027 Creator Drama Bingo";
export const DISCLAIMER = "A joke, not an accusation. No real names on any square.";

export interface BingoOptions {
  location: Location;
  history: History;
  random?: () => number;
  onDownload?: (code: string, squares: string[]) => void;
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function button(label: string, onClick: () => void): HTMLButtonElement {
  const b = el("button", undefined, label);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

export function mountBingo(root: HTMLElement, pool: Pool, opts: BingoOptions): void {
  const { location, history } = opts;
  const random = opts.random ?? Math.random;
  const requested = new URLSearchParams(location.search).get("card") ?? "";
  const decoded = decodeCode(requested);
  let code = decoded ? requested.trim().toUpperCase() : newCode(false, random);
  let squares: string[] = [];

  root.replaceChildren();
  root.append(el("h1", undefined, TITLE));
  const grid = el("ol", "bingo-grid");
  const codeLine = el("p", "bingo-code");
  root.append(grid, codeLine);

  const controls = el("div", "bingo-controls");
  const spicyLabel = el("label", "bingo-spicy");
  const spicy = el("input");
  spicy.type = "checkbox";
  spicy.checked = decoded?.spicy ?? false;
  spicyLabel.append(spicy, document.createTextNode(" Spicy squares"));
  const download = button("Download image", () => opts.onDownload?.(code, squares));
  download.hidden = !opts.onDownload;
  controls.append(
    button("Shuffle", () => show(newCode(spicy.checked, random))),
    button("Print", () => window.print()),
    download,
    spicyLabel,
  );
  spicy.addEventListener("change", () => show(newCode(spicy.checked, random)));
  root.append(controls, el("p", "bingo-disclaimer", DISCLAIMER));
  const back = el("a", "bingo-back", "← SpookyPharaoh");
  back.href = "/";
  root.append(back);

  function show(next: string) {
    code = next;
    squares = dealCard(pool, code);
    grid.replaceChildren(
      ...squares.map((text, i) => {
        const li = el("li", i === 12 ? "free" : undefined);
        li.append(el("span", undefined, text));
        return li;
      }),
    );
    codeLine.textContent = `Card ${code}`;
    history.replaceState(null, "", `${location.pathname}?card=${code}`);
  }

  show(code);
}
