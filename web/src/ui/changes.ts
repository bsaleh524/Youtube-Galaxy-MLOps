import type { ChangeEntry } from "../data";

export type { ChangeEntry };

const COLLAPSE_AT = 20;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string, text?: string) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text; // wiki titles are untrusted: text only, never HTML
  return e;
}

function names(label: string, items: { id: string; title: string }[], onPick: (id: string) => void) {
  const wrap = el("div", "changes-list");
  wrap.append(el("h4", undefined, label));
  const ul = el("ul");
  wrap.append(ul);
  const fill = (all: boolean) => {
    ul.replaceChildren();
    for (const it of all ? items : items.slice(0, COLLAPSE_AT)) {
      const li = el("li");
      const b = el("button", "link", it.title);
      b.type = "button";
      b.addEventListener("click", () => onPick(it.id));
      li.append(b);
      ul.append(li);
    }
  };
  fill(false);
  if (items.length > COLLAPSE_AT) {
    const more = el("button", "link show-all", `show all ${items.length}`);
    more.type = "button";
    more.addEventListener("click", () => {
      fill(true);
      more.remove();
    });
    wrap.append(more);
  }
  return wrap;
}

function week(e: ChangeEntry, onPick: (id: string) => void) {
  const sec = el("section", "changes-week");
  sec.append(el("h3", undefined, e.date));
  if (e.first_import) sec.append(el("p", "changes-note", "Switched from the old scrape to the Wikitubia dump"));
  const quiet = !e.first_import && e.added.length === 0 && e.deleted.length === 0 && e.updated === 0;
  if (quiet) {
    sec.append(el("p", "changes-sum", "No data changes this week"));
    return sec;
  }
  sec.append(el("p", "changes-sum", `+${e.added.length} added · −${e.deleted.length} removed from the wiki · ${e.updated} updated`));
  if (e.added.length) sec.append(names("Added", e.added, onPick));
  if (e.deleted.length) sec.append(names("Removed from the wiki", e.deleted, onPick));
  return sec;
}

/** Draw the weekly history (newest first) into `root`. Clicking a name calls onPick(id). */
export function renderChanges(
  root: HTMLElement,
  entries: ChangeEntry[],
  onPick: (id: string) => void,
  onClose?: () => void,
): void {
  const head = el("div", "changes-top");
  head.append(el("h2", undefined, "Data changes"));
  if (onClose) {
    const x = el("button", "close", "×");
    x.type = "button";
    x.setAttribute("aria-label", "Close data changes");
    x.addEventListener("click", onClose);
    head.append(x);
  }
  const body = el("div", "changes-body");
  if (entries.length === 0) body.append(el("p", "changes-sum", "No data changes yet"));
  for (const e of entries) body.append(week(e, onPick));
  root.replaceChildren(head, body);
}
