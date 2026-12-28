"""Python mirror of worker/src/names.ts: find the creator a question names ("channels like X").

Kept in step with the Worker by the shared fixture worker/test/fixtures/name_cases.json, which
both tests/test_name_lookup.py and worker/test/names.test.ts run.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

CUES: list[list[str]] = [
    ["like"],
    ["similar", "to"],
    ["such", "as"],
    ["alternatives", "to"],
    ["alternative", "to"],
    ["resembling"],
    ["than"],
]
FILLER = frozenset(
    {"videos", "video", "content", "channel", "channels", "stuff", "please", "youtube", "on"}
)
MIN_TITLE = 3


def fold_name(s: str) -> str:
    """NFKD, drop combining marks, lowercase, every run of non-letters/numbers -> one space."""
    s = "".join(
        ch
        for ch in unicodedata.normalize("NFKD", s)
        if not unicodedata.category(ch).startswith("M")
    )
    out: list[str] = []
    gap = False
    for ch in s.lower():
        if unicodedata.category(ch)[0] in "LN":
            if gap and out:
                out.append(" ")
            out.append(ch)
            gap = False
        else:
            gap = True
    return "".join(out)


@dataclass(frozen=True)
class NameHit:
    row: int
    via: str | None  # the channel name as written when the match came from an alias


def build_name_index(
    titles: list[str],
    topic_words: set[str] | frozenset[str] = frozenset(),
    aliases: list[tuple[int, str]] = (),  # type: ignore[assignment]
) -> dict[str, NameHit]:
    """Folded name -> hit. Every title key goes in first (lowest row wins); aliases then fill only
    keys no title took (lowest row wins among aliases). Short keys and topic words are left out."""
    out: dict[str, NameHit] = {}
    for row, title in enumerate(titles):
        key = fold_name(title)
        if len(key) >= MIN_TITLE and key not in topic_words and key not in out:
            out[key] = NameHit(row, None)
    for row, name in sorted(aliases, key=lambda a: a[0]):
        key = fold_name(name)
        if len(key) >= MIN_TITLE and key not in topic_words and key not in out:
            out[key] = NameHit(row, name)
    return out


def _cue_end(words: list[str], i: int) -> int | None:
    for cue in CUES:
        if words[i : i + len(cue)] == cue:
            return i + len(cue)
    return None


def find_named_creator(question: str, names: dict[str, NameHit]) -> NameHit | None:
    words = fold_name(question).split()
    while words and words[-1] in FILLER:
        words.pop()
    if not words:
        return None
    whole = names.get(" ".join(words))
    if whole is not None:
        return whole
    for i in range(len(words)):
        start = _cue_end(words, i)
        if start is None or start >= len(words):
            continue
        hit = names.get(" ".join(words[start:]))
        if hit is not None:
            return hit
    return None
