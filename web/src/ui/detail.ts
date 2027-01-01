import type { Detail } from "../data";

export type Level = 1 | 2 | 3;

export interface DetailView {
  id?: string; // stable creator id; the open why box resets when it changes (falls back to title)
  title: string;
  cluster: { name: string; colour: string };
  detail: Detail | null | "loading" | "error";
  neighbours: { id: string; title: string }[] | null;
  connections: { id: string; title: string; level: Level }[] | null;
  onSelect(id: string): void;
  onRetry(): void;
  onClose(): void;
}

const CONNECTIONS_SHOWN = 12;
export const CONN_NOTE = "Read from the YouTube Wiki by an AI; may include mistakes.";

/** Which why box is open, per panel root; survives re-renders of the same creator (details arriving, Retry). */
const openWhy = new WeakMap<HTMLElement, { who: string; open: string | null }>();

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string, text?: string) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text; // wiki text is untrusted: text only, never HTML
  return e;
}

/** Wiki data is untrusted: only http(s) URLs become links (no javascript: and the like). */
export function safeUrl(href: string | null | undefined): string | null {
  if (!href) return null;
  try {
    const u = new URL(href);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch {
    return null;
  }
}

function link(href: string, text: string) {
  const a = el("a", undefined, text);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

/** Shown when there is more than one channel, or the one channel is named differently from the creator. */
function channelList(d: Detail, title: string): HTMLElement | null {
  const chans = d.channels ?? [];
  if (!chans.length || (chans.length === 1 && chans[0].name === title)) return null;
  const wrap = el("div", "channels");
  wrap.append(el("h3", undefined, "Channels"));
  const ul = el("ul");
  for (const c of chans) {
    const li = el("li");
    const thumb = safeUrl(c.thumbnail);
    if (thumb) {
      const img = el("img", "chan-icon");
      img.setAttribute("loading", "lazy");
      img.setAttribute("referrerpolicy", "no-referrer");
      img.setAttribute("alt", "");
      img.src = thumb;
      img.addEventListener("error", () => img.remove());
      li.append(img);
    }
    const href = safeUrl(c.url);
    li.append(href ? link(href, c.name) : el("span", undefined, c.name));
    if (c.status) li.append(el("span", "chan-status", c.status));
    ul.append(li);
  }
  wrap.append(ul);
  return wrap;
}

export function renderDetail(root: HTMLElement, v: DetailView): void {
  root.replaceChildren();
  const close = el("button", "close", "×");
  close.type = "button";
  close.setAttribute("aria-label", "Close details");
  close.addEventListener("click", () => v.onClose());

  const card = el("div", "card");
  const d = typeof v.detail === "object" ? v.detail : null;
  if (d?.thumbnail) {
    const img = el("img", "thumb");
    img.setAttribute("loading", "lazy");
    img.setAttribute("referrerpolicy", "no-referrer");
    img.setAttribute("alt", "");
    img.src = d.thumbnail;
    img.addEventListener("error", () => {
      img.remove();
      card.classList.add("no-thumb");
    });
    card.append(img);
  } else {
    card.classList.add("no-thumb");
  }
  const head = el("div", "head");
  const h = el("h2", undefined, v.title);
  const cl = el("div", "cluster");
  const sw = el("span", "swatch");
  sw.style.background = v.cluster.colour;
  cl.append(sw, document.createTextNode(v.cluster.name));
  head.append(h, cl);
  card.append(head);
  root.append(close, card);

  if (v.detail === "loading") {
    root.append(el("p", "muted", "Loading details…"));
  } else if (v.detail === "error") {
    const p = el("p", "muted", "Details couldn't load. ");
    const retry = el("button", "retry", "Retry");
    retry.type = "button";
    retry.addEventListener("click", () => v.onRetry());
    p.append(retry);
    root.append(p);
  } else if (d) {
    if (d.missing_from_wiki_since) root.append(el("p", "flag", `No longer on the wiki (since ${d.missing_from_wiki_since})`));
    const deleted = d.wiki_status === "deleted";
    if (deleted) {
      root.append(el("p", "flag", `Removed from Wikitubia (noticed ${d.deleted_seen ?? "unknown date"})`));
    }
    if (d.bio) root.append(el("p", "bio", d.bio));
    const chans = channelList(d, v.title);
    if (chans) root.append(chans);
    const links = el("p", "links");
    const source = safeUrl(d.source_url);
    const youtube = safeUrl(d.youtube_url);
    if (source) links.append(link(source, deleted ? "Archived wiki page" : "Read on the YouTube Wiki"));
    if (youtube) links.append(link(youtube, "YouTube channel"));
    root.append(links);
  }

  if (v.connections && v.connections.length) {
    const conns = v.connections;
    const who = v.id ?? v.title;
    let state = openWhy.get(root);
    if (!state || state.who !== who) {
      state = { who, open: null };
      openWhy.set(root, state);
    }
    const st = state;
    let all = false;
    root.append(el("h3", undefined, "Hung out with"));
    const ul = el("ul", "neighbours");
    const whyBox = el("div", "why-slot");
    const note = el("p", "conn-note", CONN_NOTE);

    const why = (n: { id: string; title: string }) => {
      const box = el("div", "why");
      const quotes = d?.hung_out?.[n.id] ?? [];
      if (v.detail === "loading") {
        box.append(el("p", "muted", "Loading…"));
      } else {
        for (const q of quotes) {
          const p = el("p", "quote", q.text);
          p.append(document.createTextNode(" — "));
          const href = safeUrl(q.url);
          const label = `${q.page}'s page`;
          p.append(href ? link(href, label) : el("span", undefined, label));
          box.append(p);
        }
        if (quotes.length) box.append(el("p", "attrib", "Quoted from the YouTube Wiki (CC BY-SA)"));
      }
      const go = el("button", "go", `Go to ${n.title} →`);
      go.type = "button";
      go.addEventListener("click", () => v.onSelect(n.id));
      box.append(go);
      return box;
    };

    /** Rebuilds the list and box; `focusId` (a creator id, or "more") gets keyboard focus back afterwards. */
    const fill = (focusId?: string) => {
      let focusEl: HTMLButtonElement | null = null;
      ul.replaceChildren();
      whyBox.replaceChildren();
      for (const n of all ? conns : conns.slice(0, CONNECTIONS_SHOWN)) {
        const li = el("li", `s${n.level}`);
        const b = el("button", undefined, n.title);
        b.type = "button";
        const isOpen = st.open === n.id;
        b.setAttribute("aria-expanded", String(isOpen));
        b.addEventListener("click", () => {
          st.open = st.open === n.id ? null : n.id;
          fill(n.id);
          // the box sits under the whole list and can open below the fold
          if (st.open === n.id) whyBox.firstElementChild?.scrollIntoView?.({ block: "nearest" });
        });
        if (focusId === n.id) focusEl = b;
        if (focusId === "more" && !focusEl && all && conns.indexOf(n) === CONNECTIONS_SHOWN) focusEl = b;
        li.append(b);
        ul.append(li);
        if (isOpen) whyBox.append(why(n));
      }
      if (!all && conns.length > CONNECTIONS_SHOWN) {
        const li = el("li");
        const more = el("button", "show-all", `Show all (${conns.length})`);
        more.type = "button";
        more.addEventListener("click", () => {
          all = true;
          fill("more");
        });
        li.append(more);
        ul.append(li);
      }
      focusEl?.focus();
    };
    fill();
    root.append(ul, whyBox, note);
  }

  root.append(el("h3", undefined, "Similar creators"));
  if (v.neighbours === null) {
    root.append(el("p", "muted", "Loading similar creators…"));
  } else {
    const ul = el("ul", "neighbours");
    for (const n of v.neighbours) {
      const li = el("li");
      const b = el("button", undefined, n.title);
      b.type = "button";
      b.addEventListener("click", () => v.onSelect(n.id));
      li.append(b);
      ul.append(li);
    }
    root.append(ul);
  }
}
