"""Shape checks for the hand-labelled connections test set (eval/connections_labels.yaml)."""

from collections import Counter

import yaml

from pipeline.connections import TESTSET, load_testset
from pipeline.connections_label import LABELS, mention_key

KEYS = {"src", "dst", "src_title", "dst_title", "section", "sentence", "label", "source"}
KNOWN = ("VanossGaming", "Markiplier", "H3h3Productions")


def raw_rows():
    return yaml.safe_load(TESTSET.read_text(encoding="utf-8"))


def test_testset_shape():
    items = load_testset()
    assert 140 <= len(items) <= 170
    counts = Counter(lab for _, lab in items)
    assert set(counts) == set(LABELS) == {"hung_out", "feud", "mention"}
    assert min(counts.values()) >= 40
    assert len({mention_key("x", "x", m) for m, _ in items}) == len(items)  # no duplicates


def test_testset_has_sources_and_known_cases():
    rows = raw_rows()
    for r in rows:
        assert set(r) == KEYS, r
        assert r["src"].startswith("fandom_") and r["dst"].startswith("fandom_")
        assert r["source"].startswith("https://youtube.fandom.com/wiki/"), r
        assert r["sentence"].strip() and r["src_title"] != r["dst_title"]
    titles = {r["src_title"] for r in rows} | {r["dst_title"] for r in rows}
    for name in KNOWN:
        assert name in titles, name
