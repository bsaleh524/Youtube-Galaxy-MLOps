"""Parse the official Wikitubia XML dump into creator records.

Pure, deterministic functions; nothing here touches the network or the disk except iter_pages,
which streams the (449 MB) export with iterparse and clears each <page> once read.

Rules:
- A creator page is in namespace 0, not a redirect, with a [[Category:...YouTubers]] link.
- description(): the page's prose. Templates are removed except RENDER_AS_TEXT, which render
  as their first positional argument ("!" renders "|"). Refs, galleries, tables, comments,
  headings, File/Image links and categories are removed; wikilinks and bracketed external
  links render as their label; whitespace collapses to single spaces.
- channels(): one entry per infobox (INFOBOX_TEMPLATES, compared case-insensitively with
  "_" == " "), in page order: {name, url, thumbnail, status}.
  name = `display name`, else `title`, else the page title.
  url = `channel id` -> /channel/<id>; a `username` that is a channel id ("UC" + 22 chars)
  -> /channel/<id>; another `username` -> /user/<name>; else None.
  thumbnail = from `image`: a plain file name or File link, or the <gallery> line labelled
  "YouTube Icon", else the gallery's first line. The URL is Fandom's md5 image path.
- to_record(): {id, title, description, thumbnail, youtube_url, url, channels}; the top-level
  thumbnail and youtube_url are the first channel's. Page and file names are percent-encoded
  the way MediaWiki does (wfUrlencode), which matches every URL in the seed snapshot.
- unknown_fields(): infobox fields that are neither read nor in KNOWN_FIELDS, for reporting.
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import mwparserfromhell as mw
from mwparserfromhell.nodes import (
    Comment,
    ExternalLink,
    Heading,
    HTMLEntity,
    Tag,
    Template,
    Text,
    Wikilink,
)
from mwparserfromhell.wikicode import Wikicode

NS = "{http://www.mediawiki.org/xml/export-0.11/}"
WIKI_URL = "https://youtube.fandom.com/wiki/"
IMAGE_URL = "https://static.wikia.nocookie.net/youtube/images/"
THUMB_SUFFIX = "/revision/latest/scale-to-width-down/268"
URL_SAFE = ";@$!*(),/~:"  # characters MediaWiki's wfUrlencode leaves as-is

INFOBOX_TEMPLATES = ("YouTuber1", "YouTuber2", "YouTuber", "Infobox YouTuber")
# Inline templates that carry prose. Chosen from the most common templates on creator pages in
# the 2026-11-24 dump: w (Wikipedia link, 2.4K pages), c (small context note, 1.6K), lc (1.2K),
# ! (escaped pipe, 0.7K) and small (60). The rest are boxes, citations, embeds or notices.
RENDER_AS_TEXT = frozenset({"w", "c", "lc", "!", "small"})
DROP_TAGS = frozenset({"ref", "references", "gallery", "table"})
HIDDEN_NAMESPACES = frozenset({"file", "image", "category"})
READ_FIELDS = frozenset({"display name", "title", "channel id", "username", "image", "status"})
KNOWN_FIELDS: frozenset[str] = READ_FIELDS | frozenset(
    {
        "join date", "withdrawal", "vids", "style", "update", "schedule",
        "most viewed video", "first video", "channel trailer", "channel", "collab",
        "full name", "nationality", "location", "pronouns", "other media", "wiki", "wikiname",
        "wiki raw", "twitter", "twitter2", "twitter3", "twitter4", "twitter5",
        "instagram", "instagram2", "instagram3", "instagram4", "instagram5",
        "facebook", "facebook name", "facebook2", "facebook3", "facebook4", "facebook5",
        "threads", "threads2", "threads3", "threads4", "threads5",
        "bluesky", "bluesky name", "bluesky2", "bluesky3", "bluesky4", "bluesky5",
        "tiktok", "twitch",
    }
)  # fmt: skip

_INFOBOX_KEYS = frozenset(n.casefold() for n in INFOBOX_TEMPLATES)
_CATEGORY = re.compile(r"\[\[\s*category\s*:\s*([^\]|]*)", re.IGNORECASE)
_COMMENT = re.compile(r"<!--.*?(-->|$)", re.DOTALL)
_BEHAVIOR_SWITCH = re.compile(r"__[A-Z]+__")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200e\u200f\ufeff"))


@dataclass(frozen=True)
class Page:
    id: int
    ns: int
    title: str
    redirect: bool
    timestamp: str
    text: str


def iter_pages(xml_path: Path) -> Iterator[Page]:
    """Stream every <page> of a MediaWiki export 0.11 file, in file order."""
    root = None
    for event, el in ET.iterparse(xml_path, events=("start", "end")):
        if root is None:
            root = el
        if event != "end" or el.tag != NS + "page":
            continue
        page = Page(
            id=int(el.findtext(NS + "id")),
            ns=int(el.findtext(NS + "ns")),
            title=el.findtext(NS + "title") or "",
            redirect=el.find(NS + "redirect") is not None,
            timestamp=el.findtext(f"{NS}revision/{NS}timestamp") or "",
            text=el.findtext(f"{NS}revision/{NS}text") or "",
        )
        el.clear()
        root.clear()  # drop the emptied <page> from the tree too
        yield page


def is_creator_page(p: Page) -> bool:
    return (
        p.ns == 0
        and not p.redirect
        and any(c.strip().endswith("YouTubers") for c in _CATEGORY.findall(p.text))
    )


def _key(name: object) -> str:
    """Normalise a template or field name: no comments, "_" == " ", single spaces, casefold."""
    s = _COMMENT.sub("", str(name)).replace("_", " ")
    return " ".join(s.split()).casefold()


def _template_key(name: object) -> str:
    k = _key(name)
    return k.removeprefix("template:").strip()


def _hidden_link(title: str) -> bool:
    if title.startswith(":"):  # [[:Category:X]] is a visible link
        return False
    ns, sep, _ = title.partition(":")
    return bool(sep) and ns.strip().casefold() in HIDDEN_NAMESPACES


def _render(code: Wikicode | None) -> str:
    if code is None:
        return ""
    out: list[str] = []
    for node in code.nodes:
        if isinstance(node, Text):
            out.append(str(node))
        elif isinstance(node, Template):
            key = _template_key(node.name)
            if key == "!":
                out.append("|")
            elif key in RENDER_AS_TEXT:
                pos = [p for p in node.params if not p.showkey]
                if pos:
                    out.append(_render(pos[0].value))
        elif isinstance(node, Tag):
            tag = _key(node.tag)
            if tag in DROP_TAGS:
                continue
            if tag == "br":
                out.append(" ")
            elif node.contents is not None:
                out.append(_render(node.contents))
        elif isinstance(node, Wikilink):
            title = str(node.title).strip()
            if _hidden_link(title):
                continue
            out.append(_render(node.text) if node.text is not None else title.lstrip(":"))
        elif isinstance(node, ExternalLink):
            if node.brackets:
                out.append(_render(node.title) if node.title is not None else "")
            else:
                out.append(str(node.url))
        elif isinstance(node, HTMLEntity):
            out.append(node.normalize())
        elif isinstance(node, (Heading, Comment)):
            continue
        # Arguments ({{{x}}}) and anything else render as nothing.
    return "".join(out)


def _clean(s: str) -> str:
    return " ".join(s.translate(_INVISIBLE).split())


def description(wikitext: str) -> str:
    text = _render(mw.parse(wikitext))
    return _clean(_BEHAVIOR_SWITCH.sub("", text))


def _infoboxes(code: Wikicode) -> list[Template]:
    return [
        t for t in code.filter_templates(recursive=True) if _template_key(t.name) in _INFOBOX_KEYS
    ]


def _fields(box: Template) -> dict[str, str]:
    """Infobox fields as rendered plain text, keyed by normalised name (last one wins)."""
    return {_key(p.name): _clean(_render(p.value)) for p in box.params}


def _strip_file_prefix(name: str) -> str:
    ns, sep, rest = name.partition(":")
    if sep and ns.strip().casefold() in {"file", "image"}:
        return rest
    return name


def _image_file(value: Wikicode) -> str | None:
    for tag in value.filter_tags(recursive=True):
        if _key(tag.tag) != "gallery":
            continue
        lines = [ln.strip() for ln in str(tag.contents or "").splitlines() if ln.strip()]
        if not lines:
            return None
        icon = [ln for ln in lines if _key(ln.partition("|")[2]) == "youtube icon"]
        name = _strip_file_prefix((icon or lines)[0].partition("|")[0]).strip()
        return name or None
    for link in value.filter_wikilinks(recursive=True):
        title = str(link.title).strip()
        if _hidden_link(title):
            return _strip_file_prefix(title).strip() or None
    name = _strip_file_prefix(_clean(_render(value))).strip()
    return name or None


def thumbnail_url(file_name: str) -> str:
    name = "_".join(_strip_file_prefix(file_name).replace("_", " ").split())
    name = name[:1].upper() + name[1:]
    h = hashlib.md5(name.encode("utf-8")).hexdigest()
    return f"{IMAGE_URL}{h[0]}/{h[:2]}/{quote(name, safe=URL_SAFE)}{THUMB_SUFFIX}"


def _is_channel_id(s: str) -> bool:
    return s.startswith("UC") and len(s) == 24


def youtube_url(fields: dict[str, str]) -> str | None:
    cid = (fields.get("channel id") or "").strip()
    if cid:
        return f"https://www.youtube.com/channel/{quote(cid, safe=URL_SAFE)}"
    user = (fields.get("username") or "").strip()
    if not user:
        return None
    kind = "channel" if _is_channel_id(user) else "user"
    return f"https://www.youtube.com/{kind}/{quote(user, safe=URL_SAFE)}"


def channels(wikitext: str, page_title: str) -> list[dict]:
    out = []
    for box in _infoboxes(mw.parse(wikitext)):
        f = _fields(box)
        image = box.get("image").value if box.has("image") else None
        file_name = _image_file(image) if image is not None else None
        out.append(
            {
                "name": f.get("display name") or f.get("title") or page_title,
                "url": youtube_url(f),
                "thumbnail": thumbnail_url(file_name) if file_name else None,
                "status": f.get("status") or None,
            }
        )
    return out


def page_url(title: str) -> str:
    return WIKI_URL + quote(title.replace(" ", "_"), safe=URL_SAFE)


def to_record(p: Page) -> dict:
    ch = channels(p.text, p.title)
    first = ch[0] if ch else {}
    return {
        "id": f"fandom_{p.id}",
        "title": p.title,
        "description": description(p.text),
        "thumbnail": first.get("thumbnail"),
        "youtube_url": first.get("url"),
        "url": page_url(p.title),
        "channels": ch,
    }


def unknown_fields(wikitext: str) -> set[str]:
    return {
        _key(p.name)
        for box in _infoboxes(mw.parse(wikitext))
        for p in box.params
        if _key(p.name) not in KNOWN_FIELDS
    }
