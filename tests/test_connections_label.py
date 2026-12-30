import re
from dataclasses import replace

from pipeline.connections_candidates import Mention
from pipeline.connections_label import (
    LABELS,
    LabelCache,
    build_prompt,
    enrich,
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


def test_parse_label_prefers_label_field():
    assert parse_label("Reason: no feud here. Label: hung_out") == "hung_out"
    assert parse_label("Reason: they made videos. label : FEUD") == "feud"
    assert parse_label("Reason: a mention of feud only") == "mention"
    assert parse_label("Reason: hm") == "mention"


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


def _rec(pid, title, description, channels=()):
    return {
        "id": pid, "title": title, "description": description,
        "channels": [{"name": c, "url": "u"} for c in channels],
    }  # fmt: skip


def test_enrich_intro_and_channels():
    long_first = "Alpha is " + "a" * 300 + "."
    records = {
        "fandom_1": _rec("fandom_1", "A", "A is a gaming YouTuber! He plays Minecraft.",
                         ["A", "Zed", "B2", "C3", "D4", "E5"]),
        "fandom_2": _rec("fandom_2", "B", long_first + " More."),
    }
    (out,) = enrich([_m()], records)
    assert out.src_intro == "A is a gaming YouTuber! (channels: B2, C3, D4, E5)"
    assert out.dst_intro == long_first[:220]
    assert (out.src, out.sentence) == ("fandom_1", "A collabed with B.")


def test_enrich_context_window():
    desc = "One. Two is here. A collabed with B on many videos. Four! Five."
    records = {"fandom_1": _rec("fandom_1", "A", desc)}
    m = _m("A collabed with B on many videos.")
    (out,) = enrich([m], records)
    assert out.context == "Two is here. A collabed with B on many videos. Four!"
    first = enrich([_m("A collabed with B on many videos.")], {"fandom_1": _rec(
        "fandom_1", "A", "A collabed with B on many videos. Next one.")})[0]
    assert first.context == "A collabed with B on many videos. Next one."
    big = {"fandom_1": _rec("fandom_1", "A", "x" * 800 + ". A collabed with B on many videos.")}
    assert len(enrich([m], big)[0].context) == 700
    assert enrich([_m("Not in there.")], records)[0].context == ""
    assert enrich([m], records) == enrich([m], records)


def test_enrich_missing_record():
    (out,) = enrich([_m()], {})
    assert (out.src_intro, out.dst_intro, out.context) == ("", "", "")
    assert out == _m()


def test_key_changes_with_context():
    base = _m()
    a = replace(base, context="One. A collabed with B.")
    b = replace(base, context="Two. A collabed with B.")
    assert mention_key("m", "1", a) != mention_key("m", "1", b)
    assert mention_key("m", "1", base) != mention_key("m", "1", replace(base, src_intro="x"))
    assert mention_key("m", "1", base) != mention_key("m", "1", replace(base, dst_intro="x"))


def test_prompt_v3_shape():
    m = replace(_m("Alpha and Beta streamed.", "Alpha", "Beta", "Career"),
                src_intro="Alpha is a streamer.", dst_intro="")
    msgs = build_prompt(m)
    assert msgs[0]["role"] == "system"
    assert "Reply in this exact format: Reason: <at most 12 words> Label: <hung_out|feud|mention>" \
        in msgs[0]["content"]
    assert "or are family" in msgs[0]["content"]
    pairs = msgs[1:-1]
    assert len(pairs) == 24
    assert [x["role"] for x in pairs] == ["user", "assistant"] * 12
    for u, a in zip(pairs[::2], pairs[1::2], strict=True):
        assert re.fullmatch(r"Reason: [^\n]+\. Label: (hung_out|feud|mention)", a["content"])
        assert "A intro: Alpha is a gaming YouTuber.\n" in u["content"]
        assert "B intro: Beta is a YouTuber.\n" in u["content"]
        assert "Context:" not in u["content"]
    assert pairs[1]["content"] == "Reason: they made videos together. Label: hung_out"
    final = msgs[-1]
    assert final["role"] == "user"
    assert final["content"] == (
        "A: Alpha\nA intro: Alpha is a streamer.\nB: Beta\nB intro: -\nSection: Career\n"
        "Sentence: Alpha and Beta streamed."
    )
    with_ctx = build_prompt(replace(m, context="Before. Alpha and Beta streamed."))[-1]["content"]
    assert "Section: Career\nContext: Before. Alpha and Beta streamed.\nSentence: " in with_ctx


def test_label_all_stops_starting_new_chunks_after_the_deadline(tmp_path):
    cache = LabelCache(tmp_path / "l.jsonl")
    ms = [_m(f"s{i}.") for i in range(5)]
    ticks = iter([0.0, 5.0, 11.0, 99.0])  # checked before each chunk; deadline 10
    out = label_all(ms, lambda b: ["mention"] * len(b), cache, "m", "1", batch=2,
                    deadline=10.0, clock=lambda: next(ticks))
    labelled = [k for k, v in out.items() if v is not None]
    assert len(labelled) == 4  # chunks at t=0 and t=5 ran; the one at t=11 did not
    assert LabelCache(tmp_path / "l.jsonl").get(mention_key("m", "1", ms[4])) is None
