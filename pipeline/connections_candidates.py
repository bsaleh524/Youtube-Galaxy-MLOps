"""Candidate "hung out with" mentions from creator-page wikitext (rules only, no AI).

A mention is creator A's page linking creator B inside real content. Skipped: templates (infobox
fields), tables, refs, galleries, comments, links in non-main namespaces, and any section whose
heading path (parent or own) matches the drama or not-content words. A list line is one
sentence; prose splits at ". ", "! ", "? " and newlines. Targets resolve through redirects.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import mwparserfromhell as mw
import yaml

from pipeline.wikidump import HIDDEN_NAMESPACES, LANGUAGE_PREFIXES, Page, _link_namespace

DEFAULT_CONFIG = Path(__file__).with_name("connections.yaml")
MAX_SENTENCE = 300
MAX_REDIRECT_HOPS = 3
# Non-article namespaces seen as link prefixes (beyond file/category/language ones).
OTHER_NAMESPACES = frozenset(
    {
        "user", "user talk", "talk", "template", "template talk", "help", "special", "mediawiki",
        "project", "forum", "user blog", "blog", "message wall", "w", "wikipedia", "wt", "c",
        "category talk", "file talk", "module", "thread",
    }
)  # fmt: skip
SKIP_NAMESPACES = HIDDEN_NAMESPACES | LANGUAGE_PREFIXES | OTHER_NAMESPACES
DROP_TAGS = frozenset({"ref", "references", "gallery", "table", "nowiki"})

_TABLE = re.compile(r"\{\|.*?\|\}", re.DOTALL)
_HEADING = re.compile(r"^(={1,6})\s*(.*?)\s*\1\s*$")
_LIST_MARK = re.compile(r"^[*#:;]+\s*")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_PLACEHOLDER = re.compile("\x00(\\d+)\x01")
_EMPHASIS = re.compile(r"'{2,}")
_EXT_LINK = re.compile(r"\[(?:https?:)?//\S+(?:\s+([^\]]*))?\]")
_REDIRECT_TARGET = re.compile(r"\[\[\s*([^\]|]+)")


@dataclass(frozen=True)
class Mention:
    src: str
    dst: str
    src_title: str
    dst_title: str
    section: str
    sentence: str
    # Filled by connections_label.enrich (snapshot intros, surrounding sentences); collect() leaves them empty.
    src_intro: str = ""
    dst_intro: str = ""
    context: str = ""


@dataclass(frozen=True)
class Config:
    drama: re.Pattern
    not_content: re.Pattern
    hubs: frozenset[str]
    model: str
    prompt_version: str
    min_hung_out_precision: float
    max_feud_leak: int
    blocked_pairs: frozenset[frozenset[str]] = frozenset()


def _alternation(words: list[str]) -> re.Pattern:
    return re.compile("|".join(re.escape(w) for w in words), re.IGNORECASE)


def load_config(path: Path = DEFAULT_CONFIG) -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return Config(
        drama=_alternation(raw["drama_words"]),
        not_content=_alternation(raw["not_content_words"]),
        hubs=frozenset(raw.get("hubs") or []),
        model=raw["model"],
        prompt_version=str(raw["prompt_version"]),
        min_hung_out_precision=float(raw["min_hung_out_precision"]),
        max_feud_leak=int(raw["max_feud_leak"]),
        blocked_pairs=frozenset(frozenset(p) for p in raw.get("blocked_pairs") or []),
    )


def normalize_title(t: str) -> str:
    t = " ".join(t.replace("_", " ").split("#")[0].split()).lstrip(": ")
    return t[:1].upper() + t[1:]


def title_index(live: dict[str, str], redirects: dict[str, str]) -> Callable[[str], str | None]:
    """Resolve a raw link target to a creator id, following up to 3 redirects."""
    ids = {normalize_title(k): v for k, v in live.items()}
    redir = {normalize_title(k): normalize_title(v) for k, v in redirects.items()}

    def resolve(raw: str) -> str | None:
        t = normalize_title(raw)
        for _ in range(MAX_REDIRECT_HOPS + 1):
            if t in ids:
                return ids[t]
            if t not in redir:
                return None
            t = redir[t]
        return None

    return resolve


def _clean_wikitext(wikitext: str) -> str:
    """Drop comments, tables, templates, refs and galleries; keep prose and headings."""
    code = mw.parse(_TABLE.sub("", wikitext))
    for tag in code.filter_tags(recursive=True):
        if str(tag.tag).strip().casefold() in DROP_TAGS:
            _remove(code, tag)
    for node in code.filter_templates(recursive=True) + code.filter_comments():
        _remove(code, node)
    while True:  # unwrap remaining HTML tags (span, small, center, br ...), keeping contents
        tags = [t for t in code.filter_tags(recursive=True) if not t.wiki_markup]
        if not tags:
            break
        code.replace(tags[0], str(tags[0].contents) if tags[0].contents else " ")
    return str(code)


def _remove(code, node) -> None:
    try:
        code.remove(node)
    except ValueError:  # already removed with an enclosing node
        pass


def _is_content_link(title: str) -> bool:
    ns = _link_namespace(title.lstrip(":"))
    return ns not in SKIP_NAMESPACES and bool(title.strip(": "))


def _label(link) -> str:
    text = link.text if link.text is not None else str(link.title).strip().lstrip(":")
    return " ".join(str(text).split())


def _window(sentence: str, start: int, length: int) -> str:
    """At most MAX_SENTENCE chars of `sentence` around the label at [start, start+length)."""
    if len(sentence) <= MAX_SENTENCE:
        return sentence
    begin = max(0, min(start - (MAX_SENTENCE - length) // 2, len(sentence) - MAX_SENTENCE))
    return sentence[begin : begin + MAX_SENTENCE].strip()


def _line_sentences(line: str, links: list[tuple[str, str, bool]]) -> Iterable[tuple[str, str]]:
    """Yield (raw_target, sentence) for each content link in one line of cleaned wikitext."""
    body = _EMPHASIS.sub("", _EXT_LINK.sub(lambda m: m.group(1) or "", line))
    is_list = bool(_LIST_MARK.match(body))
    if is_list:
        body = _LIST_MARK.sub("", body, count=1)
    for piece in [body] if is_list else _SENTENCE_END.split(body):
        out: list[str] = []
        spans: list[tuple[int, int, int]] = []  # (link index, start, length) in the output
        pos = size = 0
        for m in _PLACEHOLDER.finditer(piece):
            out.append(piece[pos : m.start()])
            size += len(out[-1])
            pos = m.end()
            idx = int(m.group(1))
            label = links[idx][1]
            spans.append((idx, size, len(label)))
            out.append(label)
            size += len(label)
        out.append(piece[pos:])
        sentence = "".join(out)
        for idx, start, length in spans:
            if links[idx][2]:
                yield links[idx][0], _window(sentence, start, length)


def page_links(wikitext: str, cfg: Config) -> list[tuple[str, str, str]]:
    """(raw_target_title, section_path, sentence) for every surviving wikilink."""
    code = mw.parse(_clean_wikitext(wikitext))
    text, links, out, i = str(code), [], [], 0
    for idx, link in enumerate(code.filter_wikilinks(recursive=False)):
        title = str(link.title).strip()
        hidden = _link_namespace(title.lstrip(":")) in HIDDEN_NAMESPACES | LANGUAGE_PREFIXES
        links.append((title, "" if hidden else _label(link), _is_content_link(title)))
        j = text.find(str(link), i)
        out.append(text[i:j] + f"\x00{idx}\x01")
        i = j + len(str(link))
    out.append(text[i:])
    result: list[tuple[str, str, str]] = []
    stack: list[tuple[int, str]] = []
    for line in "".join(out).split("\n"):
        line = line.strip()
        if m := _HEADING.match(line):
            level, name = len(m.group(1)), " ".join(_PLACEHOLDER.sub("", m.group(2)).split())
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, name))
            continue
        parts = [name for _, name in stack]
        if any(cfg.drama.search(p) or cfg.not_content.search(p) for p in parts):
            continue
        section = " / ".join(parts)
        result += [(t, section, sent) for t, sent in _line_sentences(line, links)]
    return result


def _redirect_target(text: str) -> str | None:
    m = _REDIRECT_TARGET.search(text)
    return m.group(1).strip() if m else None


def collect(pages: Iterable[Page], live: dict[str, str], cfg: Config) -> list[Mention]:
    """Mentions between live creators; one pass over `pages`."""
    live_ids = set(live.values())
    id_title = {v: k for k, v in live.items()}
    redirects: dict[str, str] = {}
    sources: list[tuple[str, str, list[tuple[str, str, str]]]] = []
    for page in pages:
        if page.redirect:
            if (target := _redirect_target(page.text)) is not None:
                redirects[normalize_title(page.title)] = normalize_title(target)
        elif page.ns == 0 and (cid := f"fandom_{page.id}") in live_ids and cid not in cfg.hubs:
            sources.append((cid, page.title, page_links(page.text, cfg)))
    resolve = title_index(live, redirects)
    mentions = []
    for src, src_title, links in sources:
        for raw, section, sentence in links:
            dst = resolve(raw)
            if dst is None or dst == src or dst in cfg.hubs:
                continue
            mentions.append(Mention(src, dst, src_title, id_title[dst], section, sentence))
    return sorted(mentions, key=lambda m: (m.src, m.dst, m.section, m.sentence))
