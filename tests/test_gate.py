import json

import pytest

from pipeline import gate
from pipeline.gate import GateConfig, check, load_config, read_gate, write_gate

CFG = GateConfig(
    silhouette_floor=0.024,
    recall_tolerance=0.05,
    count_ratio=0.9,
    agreement_min=0.9,
    layout_move_p95_max=0.03,
)
SHA = "ab" * 32


def report(silhouette=0.03, recall=0.6, n_approved=10, creators=20000, agreement=0.97, sha=SHA):
    return {
        "version": "v2",
        "creators": creators,
        "silhouette": silhouette,
        "questions_sha256": sha,
        "summary": {
            "approved": {
                "n": n_approved,
                "recall_at_8": recall if n_approved else None,
                "mrr": 0.5,
            },
            "all": {"n": 30, "recall_at_8": 0.5, "mrr": 0.4},
            "agreement": agreement,
        },
    }


def prev(recall=0.6, creators=20000, sha=SHA):
    m = {"creators": float(creators)}
    if recall is not None:
        m["recall_at_8_approved"] = recall
    return {"version": "v1", "metrics": m, "params": {"questions_sha256": sha}}


def by_name(result):
    return {c["name"]: c for c in result["checks"]}


def test_all_pass():
    r = check(report(), prev(), CFG)
    assert r["passed"] is True and r["version"] == "v2"
    assert [c["name"] for c in r["checks"]] == [
        "silhouette",
        "recall",
        "creators",
        "agreement",
        "layout",
    ]


def test_silhouette_below_floor_fails():
    c = by_name(check(report(silhouette=0.021), prev(), CFG))["silhouette"]
    assert c["passed"] is False and "0.021" in c["reason"] and "0.024" in c["reason"]


def test_silhouette_missing_fails():
    assert by_name(check(report(silhouette=None), prev(), CFG))["silhouette"]["passed"] is False


def test_recall_drop_beyond_tolerance_fails():
    r = check(report(recall=0.54), prev(recall=0.6), CFG)
    c = by_name(r)["recall"]
    assert r["passed"] is False and c["passed"] is False and "0.540" in c["reason"]
    assert by_name(check(report(recall=0.55), prev(recall=0.6), CFG))["recall"]["passed"] is True


def test_creator_drop_fails():
    c = by_name(check(report(creators=17000), prev(creators=20000), CFG))["creators"]
    assert c["passed"] is False and "17000" in c["reason"] and "18000" in c["reason"]


def test_zero_creators_fails_even_without_previous():
    assert by_name(check(report(creators=0), None, CFG))["creators"]["passed"] is False


def test_agreement_below_min_fails():
    c = by_name(check(report(agreement=0.85), prev(), CFG))["agreement"]
    assert c["passed"] is False and "0.850" in c["reason"]


def test_no_previous_publish():
    r = check(report(), None, CFG)
    assert r["passed"] is True
    for name in ("recall", "creators"):
        assert "no previous publish" in by_name(r)[name]["reason"]


def test_no_approved_questions_skips_recall():
    c = by_name(check(report(n_approved=0), prev(), CFG))["recall"]
    assert c["passed"] is True and c["reason"].startswith("skipped (no approved questions")


def test_champion_without_recall_skips():
    c = by_name(check(report(), prev(recall=None), CFG))["recall"]
    assert c["passed"] is True and c["reason"].startswith("skipped")


def test_changed_questions_skip_recall_comparison():
    c = by_name(check(report(recall=0.1), prev(recall=0.6, sha="cd" * 32), CFG))["recall"]
    assert c["passed"] is True and "questions changed" in c["reason"]


def test_missing_config_key(tmp_path):
    p = tmp_path / "gate.yaml"
    p.write_text("silhouette_floor: 0.02\nrecall_tolerance: 0.05\ncount_ratio: 0.9\n")
    with pytest.raises(ValueError, match="agreement_min"):
        load_config(p)


def test_gate_file_roundtrip(tmp_path):
    r = check(report(), None, CFG)
    path = write_gate(r, tmp_path)
    assert path == tmp_path / "eval-v2" / "gate.json"
    assert read_gate(tmp_path, "v2")["passed"] is True
    assert read_gate(tmp_path, "nope") is None


def test_main_exit_code_and_gate_file(tmp_path, monkeypatch, capsys):
    runs = tmp_path / "runs" / "eval-v2"
    runs.mkdir(parents=True)
    (runs / "report.json").write_text(json.dumps(report(silhouette=0.01)))
    cfg = tmp_path / "gate.yaml"
    cfg.write_text(
        "silhouette_floor: 0.024\nrecall_tolerance: 0.05\ncount_ratio: 0.9\nagreement_min: 0.9\n"
        "layout_move_p95_max: 0.03\n"
    )
    build = tmp_path / "artifacts" / "galaxy" / "v2"
    build.mkdir(parents=True)
    (build / "manifest.json").write_text(json.dumps({"version": "v2", "layout": None}))
    cols = {k: [0.0, 1.0, 2.0] for k in ("x2", "y2", "x3", "y3", "z3")}
    (build / "nodes.json").write_text(json.dumps({"id": ["a", "b", "c"], **cols}))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(gate, "previous_publish", lambda data_dir: None)
    assert gate.main(["--version", "v2", "--config", str(cfg)]) == 1
    out = capsys.readouterr()
    assert "FAIL" in out.err and "silhouette" in out.err
    assert json.loads((runs / "gate.json").read_text())["passed"] is False


def test_main_without_report_explains(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert gate.main(["--version", "v9", "--config", "eval/gate.yaml"]) == 1
    assert "make eval" in capsys.readouterr().err


def lay(lineage="L1", live="L1", approved=False, move=0.007, missing=False, version="v1"):
    return {
        "lineage": lineage, "live_lineage": live, "live_version": version,
        "live_missing": missing, "approved": approved,
        "move2d": None if move is None else {"shared": 100, "median": 0.001, "p95": move, "max": 0.1},
        "move3d": None,
    }


def layout_check_of(layout, previous="prev"):
    previous = prev() if previous == "prev" else previous
    return by_name(check(report(), previous, CFG, layout))["layout"]


def test_layout_skipped_without_info():
    c = layout_check_of(None)
    assert c["passed"] is True and "skipped (no layout info)" in c["reason"]


def test_layout_no_previous_passes():
    c = layout_check_of(lay(), previous=None)
    assert c["passed"] is True and "no previous publish to compare with" in c["reason"]


def test_layout_live_missing_fails():
    c = layout_check_of(lay(missing=True, move=None))
    assert c["passed"] is False and "v1" in c["reason"] and "data/artifacts/galaxy" in c["reason"]


def test_layout_new_lineage_approved_passes():
    c = layout_check_of(lay("L2", approved=True, move=None))
    assert c["passed"] is True and "new layout L2, approved by the owner" in c["reason"]


def test_layout_new_lineage_unapproved_fails():
    c = layout_check_of(lay("L2", move=None))
    assert c["passed"] is False and "make approve-layout" in c["reason"]
    assert "waiting for owner review" in c["reason"]


def test_layout_same_lineage_too_few_shared_fails():
    c = layout_check_of(lay(move=None))
    assert c["passed"] is False and "too few shared creators" in c["reason"]


def test_layout_same_lineage_small_move_passes():
    c = layout_check_of(lay(move=0.007))
    assert c["passed"] is True and "0.7%" in c["reason"]


def test_layout_same_lineage_big_move_fails():
    c = layout_check_of(lay(move=0.05))
    assert c["passed"] is False and "5.0%" in c["reason"] and "moved more than allowed" in c["reason"]


def test_gate_config_requires_layout_move_p95_max(tmp_path):
    p = tmp_path / "gate.yaml"
    p.write_text(
        "silhouette_floor: 0.02\nrecall_tolerance: 0.05\ncount_ratio: 0.9\nagreement_min: 0.9\n"
    )
    with pytest.raises(ValueError, match="layout_move_p95_max"):
        load_config(p)


def _build(galaxy, name, lineage, shift=0.0):
    d = galaxy / name
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(
        json.dumps({"version": name, "layout": {"method": "tsne", "lineage": lineage, "cold": False}})
    )
    ids = [f"c{i}" for i in range(20)]
    xs = [float(i) for i in range(20)]
    ys = [float((i * 7) % 11) for i in range(20)]
    zs = [float((i * 3) % 5) for i in range(20)]
    # move one creator by `shift` so the movement stats are non-trivial
    xs[0] += shift
    cols = {"x2": xs, "y2": ys, "x3": xs, "y3": ys, "z3": zs}
    (d / "nodes.json").write_text(json.dumps({"id": ids, **cols}))


@pytest.mark.parametrize("shift,code", [(0.0, 0), (8.0, 1)])
def test_main_records_layout_movement(tmp_path, monkeypatch, capsys, shift, code):
    runs = tmp_path / "runs" / "eval-v2"
    runs.mkdir(parents=True)
    (runs / "report.json").write_text(json.dumps(report()))
    cfg = tmp_path / "gate.yaml"
    cfg.write_text(
        "silhouette_floor: 0.024\nrecall_tolerance: 0.05\ncount_ratio: 0.9\nagreement_min: 0.9\n"
        "layout_move_p95_max: 0.03\n"
    )
    galaxy = tmp_path / "artifacts" / "galaxy"
    _build(galaxy, "v1", "L1")
    _build(galaxy, "v2", "L1", shift=shift)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(gate, "previous_publish", lambda data_dir: prev() | {"version": "v1"})
    assert gate.main(["--version", "v2", "--config", str(cfg)]) == code
    err = capsys.readouterr().err
    assert "layout lineage L1 (live L1): move 2D median/p95/max" in err
    saved = json.loads((runs / "gate.json").read_text())["layout"]
    for key in ("move2d", "move3d"):
        assert set(saved[key]) >= {"shared", "median", "p95", "max"}
