import type { Detail } from "../data";

export interface DetailView {
  title: string;
  cluster: { name: string; colour: string };
  detail: Detail | null | "loading" | "error";
  neighbours: { id: string; title: string }[] | null;
  connections: { id: string; title: string }[] | null;
  onSelect(id: string): void;
  onRetry(): void;
  onClose(): void;
}

const CONNECTIONS_SHOWN = 12;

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
    root.append(el("h3", undefined, "Hung out with"));
    const ul = el("ul", "neighbours");
    const fill = (all: boolean) => {
      ul.replaceChildren();
      for (const n of all ? conns : conns.slice(0, CONNECTIONS_SHOWN)) {
        const li = el("li");
        const b = el("button", undefined, n.title);
        b.type = "button";
        b.addEventListener("click", () => v.onSelect(n.id));
        li.append(b);
        ul.append(li);
      }
      if (!all && conns.length > CONNECTIONS_SHOWN) {
        const li = el("li");
        const more = el("button", "show-all", `Show all (${conns.length})`);
        more.type = "button";
        more.addEventListener("click", () => fill(true));
        li.append(more);
        ul.append(li);
      }
    };
    fill(false);
    root.append(ul);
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
