import json
from pathlib import Path

from pipeline import changes
from pipeline.changes import entry, record

REPORT = {
    "dump": "20261124-cc194de3",
    "dump_date": "2026-11-24",
    "changes": {
        "added": ["fandom_1"],
        "returned": ["fandom_2"],
        "deleted": ["fandom_3"],
        "updated": ["fandom_4", "fandom_5"],
        "dropped_no_channels": ["fandom_6"],
    },
}
TITLES = {"fandom_1": "Alpha", "fandom_2": "Beta", "fandom_3": "Gamma"}


def test_entry_from_report():
    e = entry("2026-11-29", "20261124-cc194de3", {**REPORT, "first_import": True}, TITLES)
    assert e == {
        "date": "2026-11-29",
        "dump": "20261124-cc194de3",
        "first_import": True,
        "added": [{"id": "fandom_1", "title": "Alpha"}, {"id": "fandom_2", "title": "Beta"}],  # returned counts as added
        "deleted": [{"id": "fandom_3", "title": "Gamma"}],
        "updated": 2,
    }


def test_no_report_is_no_change_entry():
    assert entry("2026-12-06", None, None, {}) == {
        "date": "2026-12-06", "dump": None, "first_import": False, "added": [], "deleted": [], "updated": 0,
    }


def test_same_day_rerun_replaces_entry(tmp_path):
    p = tmp_path / "changes.json"
    record(p, entry("2026-11-22", None, None, {}))
    record(p, entry("2026-11-29", None, None, {}))
    out = record(p, entry("2026-11-29", "20261124-cc194de3", REPORT, TITLES))
    assert [e["date"] for e in out] == ["2026-11-29", "2026-11-22"]  # newest first, one per date
    assert out[0]["dump"] == "20261124-cc194de3"
    assert json.loads(p.read_text(encoding="utf-8")) == out


def test_record_keeps_the_full_history(tmp_path):
    p = tmp_path / "changes.json"
    for d in range(1, 16):
        out = record(p, entry(f"2026-12-{d:02d}", None, None, {}))
    assert len(out) == 15 and out[0]["date"] == "2026-12-15"
    assert len(json.loads(p.read_text(encoding="utf-8"))) == 15


def test_published_entries_is_the_newest_n():
    es = [entry(f"2026-12-{d:02d}", None, None, {}) for d in range(15, 0, -1)]
    out = changes.published_entries(es)
    assert len(out) == 12 and out[0]["date"] == "2026-12-15" and out[-1]["date"] == "2026-12-04"


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj), encoding="utf-8")


def _data(tmp_path, dump="20261124-cc194de3"):
    d = tmp_path
    for name, src, sha in [("s1", "seed", "aaa"), ("s2", f"dump:{dump}", "bbb")]:
        _write(d / "raw" / "snapshots" / name / "manifest.json", {"source": src, "sha256": sha})
    recs = [{"id": f"fandom_{i}", "title": t} for i, t in [(1, "Alpha"), (2, "Beta"), (3, "Gamma")]]
    _write(d / "raw" / "snapshots" / "s2" / "creators.json", recs)
    _write(d / "runs" / f"import-{dump}" / "report.json",
           {**REPORT, "dump": dump, "snapshot": "s2", "previous_snapshot_sha256": "aaa"})
    # a renamed old directory must never be picked up
    _write(d / "runs" / f"import-{dump}.old-rule" / "report.json",
           {**REPORT, "dump": dump, "snapshot": "s2", "previous_snapshot_sha256": "aaa"})
    return d


def test_main_records_newest_import_with_titles_and_first_import(tmp_path):
    d = _data(tmp_path)
    assert changes.main(["--date", "2026-11-29", "--data-dir", str(d)]) == 0
    out = json.loads((d / "changes.json").read_text(encoding="utf-8"))
    assert out[0]["first_import"] is True and out[0]["dump"] == "20261124-cc194de3"
    assert out[0]["deleted"] == [{"id": "fandom_3", "title": "Gamma"}]


def test_already_recorded_dump_is_not_reused(tmp_path):
    d = _data(tmp_path)
    changes.main(["--date", "2026-11-29", "--data-dir", str(d)])
    changes.main(["--date", "2026-12-06", "--data-dir", str(d)])
    out = json.loads((d / "changes.json").read_text(encoding="utf-8"))
    assert [e["date"] for e in out] == ["2026-12-06", "2026-11-29"]
    assert out[0]["dump"] is None and out[0]["added"] == [] and out[0]["updated"] == 0


def test_same_day_main_rerun_keeps_the_real_entry(tmp_path):
    d = _data(tmp_path)
    changes.main(["--date", "2026-11-29", "--data-dir", str(d)])
    changes.main(["--date", "2026-11-29", "--data-dir", str(d)])
    out = json.loads((d / "changes.json").read_text(encoding="utf-8"))
    assert len(out) == 1 and out[0]["dump"] == "20261124-cc194de3"


def test_report_whose_dump_mismatches_its_directory_is_ignored(tmp_path):
    d = _data(tmp_path)
    _write(d / "runs" / "import-20261201-ffffffff" / "report.json", {**REPORT, "dump": "other"})
    changes.main(["--date", "2026-11-29", "--data-dir", str(d)])
    assert json.loads((d / "changes.json").read_text(encoding="utf-8"))[0]["dump"] == "20261124-cc194de3"


def test_old_dump_is_not_recorded_again_after_many_quiet_weeks(tmp_path):
    d = _data(tmp_path)
    changes.main(["--date", "2026-11-29", "--data-dir", str(d)])
    for w in range(1, 15):
        changes.main(["--date", f"2026-12-{w:02d}", "--data-dir", str(d)])
    changes.main(["--date", "2027-01-01", "--data-dir", str(d)])
    out = json.loads((d / "changes.json").read_text(encoding="utf-8"))
    assert out[0]["date"] == "2027-01-01" and out[0]["dump"] is None and out[0]["added"] == []
    assert [e["date"] for e in out if e["dump"]] == ["2026-11-29"]  # the full history still holds it, once


def test_several_unrecorded_imports_are_merged_into_one_entry(tmp_path):
    # Two dumps landed before record-changes ran (e.g. a week whose run failed). Neither may be lost.
    d = tmp_path
    for name, src, sha in [("s0", "seed", "aaa"), ("s1", "dump:20261201-11111111", "bbb"),
                           ("s2", "dump:20261208-22222222", "ccc")]:
        _write(d / "raw" / "snapshots" / name / "manifest.json", {"source": src, "sha256": sha})
    recs = [{"id": f"fandom_{i}", "title": f"T{i}"} for i in range(1, 9)]
    _write(d / "raw" / "snapshots" / "s1" / "creators.json", recs[:7])
    _write(d / "raw" / "snapshots" / "s2" / "creators.json", recs)
    _write(d / "runs" / "import-20261201-11111111" / "report.json", {
        "dump": "20261201-11111111", "dump_date": "2026-12-01", "snapshot": "s1", "previous_snapshot_sha256": "aaa",
        "changes": {"added": ["fandom_1", "fandom_2"], "returned": [], "deleted": ["fandom_5", "fandom_6"],
                    "updated": ["fandom_7", "fandom_3"]}})
    _write(d / "runs" / "import-20261208-22222222" / "report.json", {
        "dump": "20261208-22222222", "dump_date": "2026-12-08", "snapshot": "s2", "previous_snapshot_sha256": "bbb",
        "changes": {"added": ["fandom_8"], "returned": ["fandom_5"], "deleted": ["fandom_2", "fandom_4"],
                    "updated": ["fandom_7"]}})
    changes.main(["--date", "2026-12-13", "--data-dir", str(d)])
    out = json.loads((d / "changes.json").read_text(encoding="utf-8"))
    assert len(out) == 1
    e = out[0]
    # fandom_2: added then deleted -> nets out. fandom_5: deleted then returned -> nets out.
    assert [a["id"] for a in e["added"]] == ["fandom_1", "fandom_8"]
    assert [x["id"] for x in e["deleted"]] == ["fandom_6", "fandom_4"]
    assert e["added"][1]["title"] == "T8" and e["deleted"][0]["title"] == "T6"
    assert e["updated"] == 3  # summed across reports
    assert e["dump"] == "20261208-22222222" and e["dumps"] == ["20261201-11111111", "20261208-22222222"]
    assert e["first_import"] is True  # the older report replaced the seed scrape
    # the next week neither dump comes back
    changes.main(["--date", "2026-12-20", "--data-dir", str(d)])
    nxt = json.loads((d / "changes.json").read_text(encoding="utf-8"))[0]
    assert nxt["date"] == "2026-12-20" and nxt["dump"] is None
