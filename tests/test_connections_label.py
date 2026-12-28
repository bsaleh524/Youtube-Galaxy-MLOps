from pipeline.connections_candidates import Mention
from pipeline.connections_label import (
    LABELS,
    LabelCache,
    build_prompt,
    label_all,
    mention_key,
    parse_label,
)


def _m(sentence="A collabed with B.", a="A", b="B", section="Content"):
    return Mention("fandom_1", "fandom_2", a, b, section, sentence)


def test_key_changes_with_model_and_prompt():
    m = _m()
    assert mention_key("m1", "1", m) != mention_key("m2", "1", m)
    assert mention_key("m1", "1", m) != mention_key("m1", "2", m)
    assert mention_key("m1", "1", m) == mention_key("m1", "1", m)


def test_parse_label():
    assert parse_label(" Hung_out.") == "hung_out"
    assert parse_label("feud") == "feud"
    assert parse_label("I think: mention") == "mention"
    assert parse_label("???") == "mention"
    assert parse_label("unfeud") == "mention"


def test_prompt_contains_both_names_and_sentence():
    m = _m("Alpha and Beta streamed together.", "Alpha", "Beta", "Career")
    msgs = build_prompt(m)
    assert msgs[0]["role"] == "system" and msgs[-1]["role"] == "user"
    for label in LABELS:
        assert label in msgs[0]["content"]
    user = msgs[-1]["content"]
    for s in ("Alpha", "Beta", "Career", "Alpha and Beta streamed together."):
        assert s in user


def test_only_uncached_sent_and_duplicates_once(tmp_path):
    cache = LabelCache(tmp_path / "l.jsonl")
    cached, dup1, dup2 = _m("one."), _m("two."), _m("two.")
    cache.put(mention_key("m", "1", cached), "feud")
    calls = []

    def fake(ms):
        calls.append(list(ms))
        return ["hung_out"] * len(ms)

    out = label_all([cached, dup1, dup2], fake, cache, "m", "1")
    assert calls == [[dup1]]
    assert out[mention_key("m", "1", cached)] == "feud"
    assert out[mention_key("m", "1", dup1)] == "hung_out"
    assert cache.get(mention_key("m", "1", dup1)) == "hung_out"


def test_cache_persists_across_instances(tmp_path):
    p = tmp_path / "labels.jsonl"
    LabelCache(p).put("k", "feud")
    assert LabelCache(p).get("k") == "feud"


def test_cache_survives_truncated_last_line(tmp_path):
    p = tmp_path / "labels.jsonl"
    p.write_text('{"k": "a", "l": "feud"}\n{"k": "b", "l": "hu', encoding="utf-8")
    c = LabelCache(p)
    assert c.get("a") == "feud" and c.get("b") is None
    c.put("b", "mention")
    assert LabelCache(p).get("b") == "mention"


def test_progress_reports_done_and_total(tmp_path):
    cache = LabelCache(tmp_path / "l.jsonl")
    ms = [_m(f"s{i}.") for i in range(5)]
    seen = []
    label_all(ms, lambda b: ["mention"] * len(b), cache, "m", "1", batch=2,
              progress=lambda d, t: seen.append((d, t)))
    assert seen[-1] == (5, 5)
    assert all(t == 5 for _, t in seen)
