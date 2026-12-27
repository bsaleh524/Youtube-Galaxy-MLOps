import json
from pathlib import Path

from pipeline.name_lookup import NameHit, build_name_index, find_named_creator, fold_name

FIXTURE = Path(__file__).resolve().parents[1] / "worker" / "test" / "fixtures" / "name_cases.json"


def test_fold_name():
    assert fold_name("  Café—Crème! ") == "cafe creme"
    assert fold_name("😀 Emoji Guy") == "emoji guy"


def test_shared_fixture():
    d = json.loads(FIXTURE.read_text(encoding="utf-8"))
    names = build_name_index(d["titles"], set(d["topic_words"]), [tuple(a) for a in d["aliases"]])

    def got(q):
        h = find_named_creator(q, names)
        return None if h is None else (h.row, h.via)

    assert [(c["question"], got(c["question"])) for c in d["cases"]] == [
        (c["question"], None if c["row"] is None else (c["row"], c.get("via"))) for c in d["cases"]
    ]


def test_short_titles_and_topic_words_are_not_names():
    names = build_name_index(["TJ", "Music", "Music Guy"], {"music"})
    assert names == {"music guy": NameHit(2, None)}


def test_aliases_fill_only_keys_titles_did_not_take():
    names = build_name_index(
        ["A Creator", "Other Guy", "Third"],
        frozenset({"music"}),
        [(2, "Other Guy"), (2, "Dup Name"), (1, "Dup Name"), (0, "Music"), (0, "xy")],
    )
    assert names["other guy"] == NameHit(1, None)
    assert names["dup name"] == NameHit(1, "Dup Name")
    assert "music" not in names and "xy" not in names
