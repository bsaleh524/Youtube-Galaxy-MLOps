// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest";
import { dealCard, decodeCode, encodeCode, type Pool } from "../src/bingo/card";
import { mountBingo } from "../src/bingo/page";

const POOL: Pool = {
  regular: Array.from({ length: 30 }, (_, i) => `regular square ${i}`),
  spicy: ["hot 1", "hot 2", "hot 3", "hot 4"],
};

function setup(search = "", opts: { onDownload?: (code: string, squares: string[]) => void } = {}) {
  const root = document.createElement("div");
  const location = { search, pathname: "/bingo/" } as Location;
  const replaced: string[] = [];
  const history = {
    replaceState: (_s: unknown, _t: string, url?: string | URL | null) => {
      replaced.push(String(url));
    },
  } as unknown as History;
  let n = 0.1;
  const random = () => (n = (n + 0.37) % 1);
  mountBingo(root, POOL, { location, history, random, ...opts });
  const cells = () => [...root.querySelectorAll("ol.bingo-grid li")].map((li) => li.textContent);
  const code = () => root.querySelector(".bingo-code")?.textContent?.replace("Card ", "") ?? "";
  const button = (label: string) =>
    [...root.querySelectorAll("button")].find((b) => b.textContent === label) as HTMLButtonElement | undefined;
  const toggle = () => root.querySelector<HTMLInputElement>("input[type=checkbox]")!;
  return { root, replaced, cells, code, button, toggle };
}

describe("mountBingo", () => {
  it("renders 25 cells with FREE in the centre, the code, title and disclaimer", () => {
    const { root, cells, code } = setup(`?card=${encodeCode(5, false)}`);
    expect(cells()).toHaveLength(25);
    expect(cells()[12]).toBe("FREE");
    expect(root.querySelectorAll("li.free")).toHaveLength(1);
    expect(code()).toBe(encodeCode(5, false));
    expect(root.querySelector("h1")?.textContent).toBe("2027 Creator Drama Bingo");
    expect(root.textContent).toContain("A joke, not an accusation.");
    expect(root.textContent).not.toContain("No real names");
  });

  it("opens the card from ?card= (lowercase ok)", () => {
    const c = encodeCode(9876, false);
    const { cells, code, replaced } = setup(`?card=${c.toLowerCase()}`);
    expect(cells()).toEqual(dealCard(POOL, c));
    expect(code()).toBe(c);
    expect(replaced.at(-1)).toBe(`/bingo/?card=${c}`);
  });

  it("invalid code deals a new card and replaces the URL", () => {
    const { cells, code, replaced } = setup("?card=0000");
    expect(decodeCode(code())).not.toBeNull();
    expect(cells()).toHaveLength(25);
    expect(replaced.at(-1)).toBe(`/bingo/?card=${code()}`);
  });

  it("missing code deals a new card and replaces the URL", () => {
    const { code, replaced } = setup("");
    expect(decodeCode(code())?.spicy).toBe(false);
    expect(replaced.at(-1)).toBe(`/bingo/?card=${code()}`);
  });

  it("shuffle deals a different code and updates the URL", () => {
    const { code, button, replaced } = setup("");
    const first = code();
    button("Shuffle")!.click();
    expect(code()).not.toBe(first);
    expect(replaced.at(-1)).toBe(`/bingo/?card=${code()}`);
  });

  it("spicy toggle deals a spicy card", () => {
    const { code, toggle } = setup("");
    expect(toggle().checked).toBe(false);
    toggle().checked = true;
    toggle().dispatchEvent(new Event("change"));
    expect(decodeCode(code())?.spicy).toBe(true);
  });

  it("a spicy code opens with the toggle checked", () => {
    const { toggle } = setup(`?card=${encodeCode(3, true)}`);
    expect(toggle().checked).toBe(true);
  });

  it("print button calls window.print", () => {
    const original = window.print;
    const print = vi.fn();
    window.print = print; // happy-dom has no window.print
    setup("").button("Print")!.click();
    expect(print).toHaveBeenCalledOnce();
    window.print = original;
  });

  it("download button is hidden without onDownload and calls it with code and squares when given", () => {
    expect(setup("").button("Download image")?.hidden ?? true).toBe(true);
    const onDownload = vi.fn();
    const c = encodeCode(11, false);
    const { button } = setup(`?card=${c}`, { onDownload });
    button("Download image")!.click();
    expect(onDownload).toHaveBeenCalledWith(c, dealCard(POOL, c));
  });
});

describe("marking squares", () => {
  const cellEls = (root: HTMLElement) => [...root.querySelectorAll<HTMLButtonElement>("ol.bingo-grid li button")];

  it("FREE starts marked; clicking a square marks it, clicking again unmarks it", () => {
    const { root } = setup(`?card=${encodeCode(5, false)}`);
    const cells = cellEls(root);
    expect(cells).toHaveLength(25);
    expect(cells[12].getAttribute("aria-pressed")).toBe("true");
    cells[0].click();
    expect(cells[0].getAttribute("aria-pressed")).toBe("true");
    expect(cells[0].closest("li")!.classList.contains("marked")).toBe(true);
    cells[0].click();
    expect(cells[0].getAttribute("aria-pressed")).toBe("false");
    expect(cells[0].closest("li")!.classList.contains("marked")).toBe(false);
  });

  it("five in a row turns those cells gold, and unmarking one clears it", () => {
    const { root } = setup(`?card=${encodeCode(5, false)}`);
    const cells = cellEls(root);
    for (const i of [10, 11, 13, 14]) cells[i].click(); // middle row with FREE at 12
    const win = () => [...root.querySelectorAll("ol.bingo-grid li.win")].length;
    expect(win()).toBe(5);
    expect(root.querySelector(".bingo-grid")!.classList.contains("has-bingo")).toBe(true);
    cells[11].click();
    expect(win()).toBe(0);
    expect(root.querySelector(".bingo-grid")!.classList.contains("has-bingo")).toBe(false);
  });

  it("shuffle clears the marks", () => {
    const { root, button } = setup(`?card=${encodeCode(5, false)}`);
    cellEls(root)[0].click();
    button("Shuffle")!.click();
    const marked = cellEls(root).filter((c) => c.getAttribute("aria-pressed") === "true");
    expect(marked).toHaveLength(1); // only FREE
  });
});
