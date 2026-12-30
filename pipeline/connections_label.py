"""Local AI labelling of candidate mentions (hung_out / feud / mention) with a resumable cache.

mlx-lm is imported lazily inside `mlx_labeller`, so this module imports without it.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from pipeline.connections_candidates import Mention

LABELS = ("hung_out", "feud", "mention")
Labeller = Callable[[list[Mention]], list[str]]

SYSTEM_PROMPT = """You read a sentence from creator A's YouTube wiki page that names creator B, and \
say how A and B relate TO EACH OTHER. A and B may be called by real names, nicknames or \
"he"/"she"/"they"; use the intros to match names.
hung_out: A and B themselves made content together, were in a group/crew/podcast/show/cast \
together, co-hosted, collabed, played or streamed together, appeared in each other's videos, lived \
together, are described as friends, or are family. A later falling-out does not undo this.
feud: A and B themselves are in conflict: one criticises, accuses, mocks, disses, exposes, sues, \
calls out, or responds hostilely to the other.
mention: anything else: B named in passing, an influence, compared to, the same event, reacted to \
without conflict, or the conflict in the sentence is between other people.
Judge the Sentence; the Context only helps you understand it.
Reply in this exact format: Reason: <at most 12 words> Label: <hung_out|feud|mention>"""

_SPLIT = re.compile(r"(?<=[.!?])\s+")
MAX_INTRO = 220
MAX_CONTEXT = 700
MAX_INTRO_CHANNELS = 4
CONTEXT_KEY = 50


def _intro(rec: dict | None) -> str:
    """First sentence of the creator's description, plus other channel names."""
    if not rec:
        return ""
    first = _SPLIT.split((rec.get("description") or "").strip(), 1)[0][:MAX_INTRO]
    names = {c.get("name") for c in (rec.get("channels") or []) if c.get("name")}
    names = sorted(names - {rec.get("title")})[:MAX_INTRO_CHANNELS]
    return first + (f" (channels: {', '.join(names)})" if names else "")


def _context(m: Mention, records: dict[str, dict]) -> str:
    """The sentence before, the mention's sentence and the one after, from A's description."""
    sentences = _SPLIT.split((records.get(m.src) or {}).get("description") or "")
    key = m.sentence[:CONTEXT_KEY]
    for k, s in enumerate(sentences):
        if key and key in s:
            return " ".join(sentences[max(0, k - 1) : k + 2])[:MAX_CONTEXT]
    return ""


def enrich(mentions: list[Mention], records: dict[str, dict]) -> list[Mention]:
    """Copies of `mentions` with both creators' intros and the surrounding sentences filled in."""
    return [
        replace(
            m,
            src_intro=_intro(records.get(m.src)),
            dst_intro=_intro(records.get(m.dst)),
            context=_context(m, records),
        )
        for m in mentions
    ]


def mention_key(model: str, prompt_version: str, m: Mention) -> str:
    parts = (
        model, prompt_version, m.src_title, m.dst_title, m.section, m.sentence,
        m.src_intro, m.dst_intro, m.context,
    )  # fmt: skip
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


# (A, B, section, sentence, label), each answered with the matching _REASONS entry.
_EXAMPLES = [
    ("Alpha", "Beta", "Career", "He collabed with Beta on a series of Minecraft videos.", "hung_out"),
    ("Alpha", "Beta", "Content / The Crew", "The crew includes Beta, Gamma and Delta.", "hung_out"),
    ("Alpha", "Beta", "Trivia", "Beta appears in most of his GTA V funny moments videos.", "hung_out"),
    ("Alpha", "Beta", "Personal life", "Al is best friends with Beta, despite their rivalry.",
     "hung_out"),
    ("Alpha", "Beta", "History", "He and Beta ran a cooking channel until they fell out in 2020.",
     "hung_out"),
    ("Alpha", "Beta", "Career", "Alpha accused Beta of stealing his videos.", "feud"),
    ("Alpha", "Beta", "Content", "His videos criticise creators such as Beta and Gamma.", "feud"),
    ("Alpha", "Beta", "Trivia", "Beta responded to the video, calling Alpha a fraud.", "feud"),
    ("Alpha", "Beta", "Early life", "Alpha was inspired by Beta to start a channel.", "mention"),
    ("Alpha", "Beta", "Trivia", "Both Alpha and Beta attended VidCon 2019.", "mention"),
    ("Alpha", "Beta", "Content", "He made a video about the feud between Beta and Gamma.",
     "mention"),
    ("Alpha", "Beta", "Content", "Gamma sued Beta over a thumbnail, which Alpha covered.", "mention"),
]
_REASONS = [
    "they made videos together", "B is in A's crew", "B is in A's videos",
    "described as best friends", "they ran a channel together", "A accuses B",
    "A criticises B", "B attacks A", "B only inspired A", "only the same event",
    "the feud is between other people", "the lawsuit is between other people",
]  # fmt: skip


def _user(src: str, dst: str, src_intro: str, dst_intro: str, section: str, context: str,
          sentence: str) -> str:
    u = f"A: {src}\nA intro: {src_intro or '-'}\nB: {dst}\nB intro: {dst_intro or '-'}\n"
    u += f"Section: {section}\n"
    if context:
        u += f"Context: {context}\n"
    return u + f"Sentence: {sentence}"


def _prefix_messages() -> list[dict]:
    """System prompt and worked examples: identical for every item (cached once by mlx_labeller)."""
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    for (src, dst, section, sentence, label), reason in zip(_EXAMPLES, _REASONS, strict=True):
        intro_a, intro_b = f"{src} is a gaming YouTuber.", f"{dst} is a YouTuber."
        msgs.append(
            {"role": "user", "content": _user(src, dst, intro_a, intro_b, section, "", sentence)}
        )
        msgs.append({"role": "assistant", "content": f"Reason: {reason}. Label: {label}"})
    return msgs


def build_prompt(m: Mention) -> list[dict]:
    final = _user(
        m.src_title, m.dst_title, m.src_intro, m.dst_intro, m.section, m.context, m.sentence
    )
    return _prefix_messages() + [{"role": "user", "content": final}]


_WORD = "|".join(LABELS)
_LABEL_FIELD = re.compile(rf"label\s*:\s*({_WORD})", re.IGNORECASE)
_LABEL_WORD = re.compile(rf"(?<![A-Za-z0-9_])({_WORD})(?![A-Za-z0-9_])", re.IGNORECASE)


def parse_label(text: str) -> str:
    """The `Label: x` field; else the first whole-word label anywhere; else mention."""
    found = _LABEL_FIELD.search(text) or _LABEL_WORD.search(text)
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
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, str | None]:
    """Label every uncached mention. With a deadline, stop before starting a chunk once the
    clock passes it; labels written so far stay in the cache, so the next call resumes."""
    keyed = {mention_key(model, prompt_version, m): m for m in mentions}
    todo = [(k, m) for k, m in keyed.items() if cache.get(k) is None]
    total = len(todo)
    for i in range(0, total, batch):
        if deadline is not None and clock() >= deadline:
            break
        chunk = todo[i : i + batch]
        for (k, _), label in zip(chunk, labeller([m for _, m in chunk]), strict=True):
            cache.put(k, label)
        if progress:
            progress(i + len(chunk), total)
    return {k: cache.get(k) for k in keyed}


def mlx_labeller(model_id: str) -> Labeller:
    """Qwen chat model via mlx-lm. The shared prefix (system + examples) is run once into a KV
    cache; each item then only processes its own final user turn from a copy of that cache."""
    import copy

    import mlx.core as mx
    from mlx_lm import generate, load
    from mlx_lm.models.cache import make_prompt_cache

    model, tokenizer = load(model_id)
    probe = tokenizer.apply_chat_template(
        build_prompt(Mention("", "", "", "", "", "")), add_generation_prompt=True, tokenize=False
    )
    prefix = probe[: probe.rindex("<|im_start|>user")]
    base = make_prompt_cache(model)
    model(mx.array(tokenizer.encode(prefix))[None], cache=base)
    mx.eval([c.state for c in base])

    def run(mentions: list[Mention]) -> list[str]:
        outputs = []
        for m in mentions:
            full = tokenizer.apply_chat_template(
                build_prompt(m), add_generation_prompt=True, tokenize=False
            )
            if not full.startswith(prefix):
                raise RuntimeError("prompt does not start with the cached prefix")
            rest = tokenizer.encode(full[len(prefix) :], add_special_tokens=False)
            out = generate(
                model, tokenizer, prompt=rest, max_tokens=32, prompt_cache=copy.deepcopy(base)
            )
            outputs.append(parse_label(out))
        return outputs

    return run
