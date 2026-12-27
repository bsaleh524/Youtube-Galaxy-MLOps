import json
from pathlib import Path

import pytest

from pipeline.import_dump import import_dump, merge, token_overlap
from pipeline.snapshot import current_dir, load_current, write_snapshot

MINI = Path(__file__).parent / "fixtures" / "wikidump" / "mini.xml"
D1, D2, D3 = "2026-11-24", "2026-12-01", "2026-12-08"


def rec(pid: int, description: str = "text", **extra) -> dict:
    return {
        "id": f"fandom_{pid}",
        "title": f"Page {pid}",
        "description": description,
        "thumbnail": None,
        "youtube_url": None,
        "url": f"https://youtube.fandom.com/wiki/Page_{pid}",
        "channels": [{"url": "https://www.youtube.com/@c", "name": "c"}],
        "wiki_status": "live",
        **extra,
    }


def parsed_of(*records: dict, creator: bool = True) -> dict[str, dict]:
    out = {}
    for r in records:
        r = {k: v for k, v in r.items() if k != "wiki_status"}
        out[r["id"]] = {**r, "_is_creator": creator}
    return out


def by_id(records: list[dict]) -> dict[str, dict]:
    return {r["id"]: r for r in records}


def test_merge_marks_missing_as_deleted_and_keeps_fields():
    old = rec(1, "old", thumbnail="https://img/1.png", youtube_url="https://www.youtube.com/@one")
    merged, changes = merge([old], {}, D1)
    (got,) = merged
    assert got["description"] == "old"
    assert (
        got["thumbnail"] == "https://img/1.png"
        and got["youtube_url"] == "https://www.youtube.com/@one"
    )
    assert got["wiki_status"] == "deleted" and got["deleted_seen"] == D1
    assert changes["deleted"] == ["fandom_1"]


def test_merge_redirect_counts_as_deleted(tmp_path):
    # fandom_4351 (MATTHEWGU4) is a redirect in mini.xml, so it is absent from parsed
    write_snapshot([rec(4351, "was an article")], tmp_path / "raw", source="seed")
    report = import_dump(MINI, tmp_path / "raw", "mini", D1)
    got = by_id(load_current(tmp_path / "raw")[0])["fandom_4351"]
    assert got["wiki_status"] == "deleted" and got["description"] == "was an article"
    assert "fandom_4351" in report["changes"]["deleted"]


def test_merge_new_creator_needs_category():
    new = rec(2, "new")
    merged, changes = merge([], parsed_of(new, creator=False), D1)
    assert merged == [] and changes["added"] == []
    merged, changes = merge([], parsed_of(new, creator=True), D1)
    assert merged == [new] and changes["added"] == ["fandom_2"]
    assert "_is_creator" not in merged[0]


def test_tracked_id_survives_category_loss():
    old = rec(3, "old")
    merged, changes = merge([old], parsed_of(rec(3, "new"), creator=False), D1)
    assert merged == [rec(3, "new")]
    assert changes["updated"] == ["fandom_3"] and changes["deleted"] == []


def test_delete_restore_delete():
    prev = [rec(4)]
    prev, _ = merge(prev, {}, D1)
    assert prev[0]["deleted_seen"] == D1 and prev[0]["wiki_status"] == "deleted"
    prev, changes = merge(prev, parsed_of(rec(4)), D2)
    assert prev[0]["wiki_status"] == "live" and "deleted_seen" not in prev[0]
    assert changes["returned"] == ["fandom_4"] and changes["updated"] == []
    prev, _ = merge(prev, {}, D3)
    assert prev[0]["wiki_status"] == "deleted" and prev[0]["deleted_seen"] == D3


def test_deleted_seen_kept_on_later_imports():
    prev, _ = merge([rec(5)], {}, D1)
    prev, changes = merge(prev, {}, D2)
    assert prev[0]["deleted_seen"] == D1
    assert changes == {
        "added": [],
        "deleted": [],
        "returned": [],
        "updated": [],
        "dropped_no_channels": [],
    }


def test_merge_sorts_by_numeric_pageid():
    merged, _ = merge([rec(100), rec(9)], parsed_of(rec(20), rec(100), rec(9)), D1)
    assert [r["id"] for r in merged] == ["fandom_9", "fandom_20", "fandom_100"]


def _seed(root: Path) -> None:
    previous = [
        rec(557475, "PaperPlane is an old seed description."),  # creator page
        rec(
            543004, "tracked, now a disambiguation page"
        ),  # ns 0 article without a YouTubers category
        rec(4351, "now a redirect"),
        rec(1681, "now a user page"),  # ns 2
    ]
    write_snapshot(previous, root, source="seed")


def test_import_is_byte_identical(tmp_path):
    a, b = tmp_path / "a" / "raw", tmp_path / "b" / "raw"
    _seed(a)
    _seed(b)
    import_dump(MINI, a, "mini", D1)
    import_dump(MINI, b, "mini", D1)
    data_a = (current_dir(a) / "creators.json").read_bytes()
    assert data_a == (current_dir(b) / "creators.json").read_bytes()
    got = by_id(json.loads(data_a))
    assert "fandom_543004" not in got  # its page has no channels: dropped, not marked deleted
    assert got["fandom_557475"]["title"] == "PaperPlane"
    assert got["fandom_1681"]["wiki_status"] == "deleted"
    assert "fandom_125281" in got and "fandom_900001" in got  # new creators admitted


def test_import_report(tmp_path):
    raw = tmp_path / "raw"
    _seed(raw)
    report = import_dump(MINI, raw, "mini", D1)
    saved = json.loads(
        (tmp_path / "runs" / "import-mini" / "report.json").read_text(encoding="utf-8")
    )
    assert saved == report
    assert report["unchanged"] is False
    assert report["counts"]["deleted"] == 2 and report["counts"]["newly_deleted"] == 2
    assert report["counts"]["live"] == report["counts"]["records"] - 2
    assert sorted(report["changes"]["deleted"]) == ["fandom_1681", "fandom_4351"]
    assert "fandom_125281" in report["changes"]["added"]
    assert set(report["changes"]["updated"]) == {"fandom_557475"}
    assert isinstance(report["unknown_fields"], dict)
    assert isinstance(report["zero_channel_pages"], int)
    assert 0.0 <= report["seed_text_overlap"] <= 1.0
    assert json.loads((current_dir(raw) / "manifest.json").read_text())["source"] == "dump:mini"


def test_unchanged_import_writes_no_snapshot(tmp_path):
    raw = tmp_path / "raw"
    _seed(raw)
    first = import_dump(MINI, raw, "mini", D1)
    snaps = sorted(p.name for p in (raw / "snapshots").iterdir())
    # nothing changed, so the later date is not stamped anywhere
    second = import_dump(MINI, raw, "mini", D2)
    assert first["unchanged"] is False and second["unchanged"] is True
    assert sorted(p.name for p in (raw / "snapshots").iterdir()) == snaps
    assert second["changes"] == {
        "added": [],
        "deleted": [],
        "returned": [],
        "updated": [],
        "dropped_no_channels": [],
    }
    # the re-run must not overwrite the report of the import that made the snapshot
    saved = json.loads(
        (tmp_path / "runs" / "import-mini" / "report.json").read_text(encoding="utf-8")
    )
    assert saved == first


@pytest.mark.parametrize(
    ("new", "old", "want"),
    [
        ("a b c", "a b c", 1.0),
        ("a b", "c d", 0.0),
        ("", "", 1.0),
        ("A, b!", "a B", 1.0),
        ("a b", "a b c d", 0.5),
    ],
)
def test_token_overlap(new, old, want):
    assert token_overlap(new, old) == pytest.approx(want)


def test_tracked_live_record_losing_channels_is_dropped():
    old = rec(1, "old")
    merged, changes = merge([old], parsed_of(rec(1, "new", channels=[])), D1)
    assert merged == []
    assert all("fandom_1" not in v for k, v in changes.items() if k != "dropped_no_channels")
    assert changes["dropped_no_channels"] == ["fandom_1"]


def test_deleted_record_returning_without_channels_is_dropped():
    old = rec(1, "old", wiki_status="deleted", deleted_seen=D1)
    merged, changes = merge([old], parsed_of(rec(1, "back", channels=[])), D2)
    assert merged == [] and changes["returned"] == []
    assert changes["dropped_no_channels"] == ["fandom_1"]


def test_new_creator_without_channels_is_not_added():
    merged, changes = merge([], parsed_of(rec(2, "new", channels=[])), D1)
    assert merged == [] and changes["added"] == []
    merged, changes = merge([], parsed_of(rec(2, "new")), D1)
    assert [r["id"] for r in merged] == ["fandom_2"] and changes["added"] == ["fandom_2"]


def test_absent_deleted_record_without_channels_is_kept():
    old = rec(3, "gone", channels=[], wiki_status="deleted", deleted_seen=D1)
    merged, changes = merge([old], {}, D2)
    assert merged == [old] and changes["dropped_no_channels"] == []


def test_report_counts_dropped_titles(tmp_path):
    raw = tmp_path / "raw"
    _seed(raw)
    report = import_dump(MINI, raw, "mini", D1)
    # fandom_543004 (disambiguation page, no infobox channels) is dropped; titles come from the old record
    assert report["dropped_no_channels"] == 1
    assert report["dropped_no_channels_titles"] == ["Page 543004"]
    assert report["changes"]["dropped_no_channels"] == ["fandom_543004"]
    assert report["zero_channel_pages"] == 0
