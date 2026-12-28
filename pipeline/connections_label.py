"""Local AI labelling of candidate mentions (hung_out / feud / mention) with a resumable cache.

mlx-lm is imported lazily inside `mlx_labeller`, so this module imports without it.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path

from pipeline.connections_candidates import Mention

LABELS = ("hung_out", "feud", "mention")
Labeller = Callable[[list[Mention]], list[str]]

SYSTEM_PROMPT = """You classify how one YouTube creator's wiki page mentions another creator.
Answer with exactly one label word and nothing else:
hung_out: they made content together, were in a group/crew/podcast together, co-hosted, collabed, \
lived together, or are described as friends.
feud: conflict, criticism, accusation, diss, drama, a lawsuit, or one exposing/reacting to the other.
mention: anything else (named in passing, inspired by, compared to, reacted to without conflict, \
same game or event).

Examples:
A: Alpha | B: Beta | Section: Career | Sentence: Alpha and Beta collabed on a series of videos.
hung_out
A: Alpha | B: Beta | Section: Members | Sentence: Beta is a member of the Alpha crew.
hung_out
A: Alpha | B: Beta | Section: Career | Sentence: Alpha accused Beta of stealing his videos.
feud
A: Alpha | B: Beta | Section: Early life | Sentence: Alpha was inspired by Beta.
mention
A: Alpha | B: Beta | Section: Trivia | Sentence: Both Alpha and Beta played at the 2019 event.
mention"""


def mention_key(model: str, prompt_version: str, m: Mention) -> str:
    parts = (model, prompt_version, m.src_title, m.dst_title, m.section, m.sentence)
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def build_prompt(m: Mention) -> list[dict]:
    user = (
        f"A: {m.src_title} | B: {m.dst_title} | Section: {m.section} | Sentence: {m.sentence}\n"
        "Answer with exactly one label: hung_out, feud or mention."
    )
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


_WORD = "|".join(LABELS)
_LABEL_WORD = re.compile(rf"(?<![A-Za-z0-9_])({_WORD})(?![A-Za-z0-9_])", re.IGNORECASE)


def parse_label(text: str) -> str:
    found = _LABEL_WORD.search(text)
    return found.group(1).lower() if found else "mention"


class LabelCache:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._labels: dict[str, str] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                    self._labels[row["k"]] = row["l"]
                except (ValueError, KeyError, TypeError):
                    continue

    def get(self, key: str) -> str | None:
        return self._labels.get(key)

    def put(self, key: str, label: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        needs_newline = False
        if self.path.exists() and self.path.stat().st_size > 0:
            with self.path.open("rb") as f:
                f.seek(-1, 2)
                needs_newline = f.read(1) != b"\n"
        with self.path.open("a", encoding="utf-8") as f:
            if needs_newline:
                f.write("\n")
            f.write(json.dumps({"k": key, "l": label}) + "\n")
            f.flush()
        self._labels[key] = label


def label_all(
    mentions: list[Mention],
    labeller: Labeller,
    cache: LabelCache,
    model: str,
    prompt_version: str,
    batch: int = 16,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, str]:
    keyed = {mention_key(model, prompt_version, m): m for m in mentions}
    todo = [(k, m) for k, m in keyed.items() if cache.get(k) is None]
    total = len(todo)
    for i in range(0, total, batch):
        chunk = todo[i : i + batch]
        for (k, _), label in zip(chunk, labeller([m for _, m in chunk]), strict=True):
            cache.put(k, label)
        if progress:
            progress(i + len(chunk), total)
    return {k: cache.get(k) for k in keyed}


def mlx_labeller(model_id: str) -> Labeller:
    from mlx_lm import generate, load

    model, tokenizer = load(model_id)

    def run(mentions: list[Mention]) -> list[str]:
        outputs = []
        for m in mentions:
            prompt = tokenizer.apply_chat_template(
                build_prompt(m), add_generation_prompt=True, tokenize=False
            )
            outputs.append(parse_label(generate(model, tokenizer, prompt=prompt, max_tokens=4)))
        return outputs

    return run
