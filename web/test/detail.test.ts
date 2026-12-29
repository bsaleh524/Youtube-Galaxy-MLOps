// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest";
import type { Detail } from "../src/data";
import { renderDetail, type DetailView } from "../src/ui/detail";

const DETAIL: Detail = {
  bio: "Makes videos about trains.",
  source_url: "https://youtube.fandom.com/wiki/Train_Guy",
  youtube_url: "https://www.youtube.com/channel/UC123",
  thumbnail: "https://static.wikia.nocookie.net/youtube/images/x.png",
};

function view(over: Partial<DetailView> = {}): DetailView {
  return {
    title: "Train Guy",
    cluster: { name: "Railway Fans", colour: "#ff0000" },
    detail: DETAIL,
    neighbours: [{ id: "fandom_2", title: "Rail Gal" }],
    connections: null,
    onSelect: vi.fn(),
    onRetry: vi.fn(),
    onClose: vi.fn(),
    ...over,
  };
}

function render(over: Partial<DetailView> = {}) {
  const el = document.createElement("div");
  const v = view(over);
  renderDetail(el, v);
  return { el, v };
}

const links = (el: HTMLElement) => Array.from(el.querySelectorAll("a"));

describe("detail panel", () => {
  it("links the wiki source page in a new tab", () => {
    const a = links(render().el).find((l) => l.textContent === "Read on the YouTube Wiki")!;
    expect(a.href).toBe(DETAIL.source_url);
    expect(a.target).toBe("_blank");
    expect(a.rel).toBe("noopener noreferrer");
  });

  it("shows a YouTube link only when there is one", () => {
    expect(links(render().el).some((l) => l.href === DETAIL.youtube_url)).toBe(true);
    const { el } = render({ detail: { ...DETAIL, youtube_url: null } });
    expect(links(el).some((l) => /youtube\.com/.test(l.href))).toBe(false);
  });

  it("loads the thumbnail lazily without a referrer and falls back to text", () => {
    const { el } = render();
    const img = el.querySelector("img")!;
    expect(img.getAttribute("loading")).toBe("lazy");
    expect(img.getAttribute("referrerpolicy")).toBe("no-referrer");
    expect(img.getAttribute("alt")).toBe("");
    img.dispatchEvent(new Event("error"));
    expect(el.querySelector("img")).toBeNull();
    expect(el.querySelector(".card")!.classList.contains("no-thumb")).toBe(true);
  });

  it("renders no image without a thumbnail", () => {
    expect(render({ detail: { ...DETAIL, thumbnail: null } }).el.querySelector("img")).toBeNull();
  });

  it("shows a bio containing HTML as text", () => {
    const { el } = render({ detail: { ...DETAIL, bio: "<img src=x onerror=alert(1)>", thumbnail: null } });
    expect(el.querySelector("img")).toBeNull();
    expect(el.textContent).toContain("<img src=x onerror=alert(1)>");
  });

  it("flags pages that are gone from the wiki", () => {
    const { el } = render({ detail: { ...DETAIL, missing_from_wiki_since: "2026-12-01" } });
    expect(el.textContent).toContain("No longer on the wiki (since 2026-12-01)");
  });

  it("keeps title, cluster and neighbours when details fail, with a retry", () => {
    const { el, v } = render({ detail: "error" });
    expect(el.textContent).toContain("Details couldn't load");
    expect(el.textContent).toContain("Train Guy");
    expect(el.textContent).toContain("Railway Fans");
    expect(el.textContent).toContain("Rail Gal");
    Array.from(el.querySelectorAll("button")).find((b) => b.textContent === "Retry")!.click();
    expect(v.onRetry).toHaveBeenCalled();
  });

  it("shows a loading line while details load", () => {
    expect(render({ detail: "loading" }).el.textContent).toContain("Loading details…");
  });

  it("selects a neighbour by id", () => {
    const { el, v } = render();
    Array.from(el.querySelectorAll("button")).find((b) => b.textContent === "Rail Gal")!.click();
    expect(v.onSelect).toHaveBeenCalledWith("fandom_2");
  });

  it("says similar creators are loading", () => {
    expect(render({ neighbours: null }).el.textContent).toContain("Loading similar creators…");
  });

  it("closes", () => {
    const { el, v } = render();
    (el.querySelector("button.close") as HTMLButtonElement).click();
    expect(v.onClose).toHaveBeenCalled();
  });
});

describe("detail panel channels and removal", () => {
  const CH = (name: string, url: string, thumbnail: string | null = null) => ({ name, url, thumbnail, status: "active" });

  it("lists several channels with names, links and status", () => {
    const { el } = render({
      detail: {
        ...DETAIL,
        channels: [
          CH("Train Guy", "https://www.youtube.com/channel/UC1", "https://yt3.example/a.jpg"),
          CH("Train Guy Live", "https://www.youtube.com/channel/UC2"),
        ],
      },
    });
    const list = el.querySelector(".channels")!;
    expect(list.querySelector("h3")?.textContent ?? el.textContent).toContain("Channels");
    const a = Array.from(list.querySelectorAll("a"));
    expect(a.map((x) => x.textContent)).toEqual(["Train Guy", "Train Guy Live"]);
    expect(a[1].href).toBe("https://www.youtube.com/channel/UC2");
    expect(a[1].rel).toBe("noopener noreferrer");
    expect(list.textContent).toContain("active");
    expect(list.querySelectorAll("img").length).toBe(1);
  });

  it("lists one channel whose name differs from the title", () => {
    const { el } = render({ detail: { ...DETAIL, channels: [CH("Rail Hour", "https://www.youtube.com/channel/UC1")] } });
    expect(el.querySelector(".channels")).not.toBeNull();
  });

  it("shows no list for one channel named like the title", () => {
    const { el } = render({ detail: { ...DETAIL, channels: [CH("Train Guy", "https://www.youtube.com/channel/UC1")] } });
    expect(el.querySelector(".channels")).toBeNull();
    expect(el.textContent).not.toContain("Channels");
  });

  it("never links a channel with an unsafe url", () => {
    const { el } = render({
      detail: { ...DETAIL, channels: [CH("A", "javascript:alert(1)"), CH("B", "https://www.youtube.com/channel/UC2")] },
    });
    expect(el.querySelector(".channels")!.innerHTML).not.toContain("javascript:");
  });

  it("shows the removed badge and archive link text for deleted creators", () => {
    const { el } = render({
      detail: {
        ...DETAIL,
        wiki_status: "deleted",
        deleted_seen: "2026-12-20",
        source_url: "https://web.archive.org/web/2026/https://youtube.fandom.com/wiki/Train_Guy",
      },
    });
    expect(el.textContent).toContain("Removed from Wikitubia (noticed 2026-12-20)");
    const a = links(el).find((l) => l.textContent === "Archived wiki page")!;
    expect(a.href).toContain("web.archive.org");
    expect(links(el).some((l) => l.textContent === "Read on the YouTube Wiki")).toBe(false);
  });

  it("shows no badge for live or old details", () => {
    expect(render().el.textContent).not.toContain("Removed from Wikitubia");
    expect(render({ detail: { ...DETAIL, wiki_status: "live" } }).el.textContent).not.toContain("Removed from Wikitubia");
  });
});

describe("detail panel links from wiki data", () => {
  it("never renders a non-http(s) link", () => {
    const { el } = render({
      detail: { ...DETAIL, youtube_url: "javascript:alert(1)", source_url: "javascript:alert(2)", thumbnail: null },
    });
    expect(links(el).some((l) => l.getAttribute("href")?.startsWith("javascript:"))).toBe(false);
  });

  describe("Hung out with", () => {
    const conns = (n: number) => Array.from({ length: n }, (_, k) => ({ id: `c${k}`, title: `Friend ${k}` }));
    const heads = (el: HTMLElement) => Array.from(el.querySelectorAll("h3")).map((h) => h.textContent);

    it("shows Hung out with above Similar creators", () => {
      const { el, v } = render({ connections: conns(2) });
      expect(heads(el).filter((t) => t === "Hung out with" || t === "Similar creators")).toEqual(["Hung out with", "Similar creators"]);
      const b = Array.from(el.querySelectorAll("button")).find((x) => x.textContent === "Friend 1")!;
      b.click();
      expect(v.onSelect).toHaveBeenCalledWith("c1");
    });

    it("hides section when there are none or still loading", () => {
      expect(heads(render({ connections: [] }).el)).not.toContain("Hung out with");
      expect(heads(render({ connections: null }).el)).not.toContain("Hung out with");
    });

    it("shows 12 then Show all (N)", () => {
      const { el } = render({ connections: conns(15) });
      const count = () => Array.from(el.querySelectorAll("button")).filter((b) => b.textContent?.startsWith("Friend")).length;
      expect(count()).toBe(12);
      const all = Array.from(el.querySelectorAll("button")).find((b) => b.textContent === "Show all (15)")!;
      all.click();
      expect(count()).toBe(15);
      expect(Array.from(el.querySelectorAll("button")).some((b) => b.textContent === "Show all (15)")).toBe(false);
    });
  });
});
