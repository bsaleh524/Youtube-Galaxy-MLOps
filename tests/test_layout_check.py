import json

import numpy as np
import pytest

from pipeline import layout_check as lc


def make_build(root, name, ids, xy2, xyz3, lineage="L1"):
    d = root / name
    d.mkdir(parents=True)
    layout = None if lineage is None else {"method": "tsne", "lineage": lineage, "cold": False}
    (d / "manifest.json").write_text(json.dumps({"version": name, "layout": layout}))
    (d / "nodes.json").write_text(json.dumps({
        "id": list(ids),
        "x2": xy2[:, 0].tolist(), "y2": xy2[:, 1].tolist(),
        "x3": xyz3[:, 0].tolist(), "y3": xyz3[:, 1].tolist(), "z3": xyz3[:, 2].tolist(),
    }))
    return d


def cloud(n=50, seed=0):
    rng = np.random.default_rng(seed)
    return [f"c{i}" for i in range(n)], rng.normal(size=(n, 2)), rng.normal(size=(n, 3))


def test_movement_zero_for_rotated_scaled_copy():
    ids, p, _ = cloud()
    t = np.pi / 3
    R = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
    m = lc.movement(ids, 2.5 * p @ R + 7, ids, p)
    assert m["shared"] == 50 and m["max"] < 1e-6 and m["p95"] < 1e-6


def test_movement_share_of_width():
    ids, p, _ = cloud(200)
    new = p.copy()
    width = np.ptp(p, axis=0).max()
    new[0] += np.array([0.1 * width, 0.0])
    m = lc.movement(ids, new, ids, p)
    assert m["max"] == pytest.approx(0.1, abs=0.02)
    assert m["median"] < 0.01


def test_movement_none_when_too_few_shared():
    ids, p, _ = cloud(10)
    other = [f"z{i}" for i in range(10)]
    assert lc.movement(other[:2] + ids[:2], p[:4], ids, p) is None
    assert lc.movement(other, p, ids, p) is None


def test_status_same_lineage_measures(tmp_path):
    ids, p2, p3 = cloud()
    old = make_build(tmp_path, "old", ids, p2, p3)
    new = make_build(tmp_path, "new", ids, p2 + 0.0, p3)
    s = lc.status(new, old, tmp_path / "a.json")
    assert s["lineage"] == s["live_lineage"] == "L1" and s["live_missing"] is False
    assert s["live_version"] == "old"
    assert s["move2d"]["p95"] < 1e-6 and s["move3d"]["shared"] == 50


def test_status_new_lineage_unapproved(tmp_path):
    ids, p2, p3 = cloud()
    old = make_build(tmp_path, "old", ids, p2, p3, "L1")
    new = make_build(tmp_path, "new", ids, p2, p3, "L2")
    s = lc.status(new, old, tmp_path / "a.json")
    assert s["lineage"] == "L2" and s["live_lineage"] == "L1"
    assert s["approved"] is False and s["move2d"] is None and s["move3d"] is None


def test_status_live_missing(tmp_path):
    ids, p2, p3 = cloud()
    new = make_build(tmp_path, "new", ids, p2, p3)
    s = lc.status(new, tmp_path / "gone", tmp_path / "a.json")
    assert s["live_missing"] is True and s["live_version"] == "gone"


def test_approve_appends_and_status_sees_it(tmp_path):
    ids, p2, p3 = cloud()
    old = make_build(tmp_path, "old", ids, p2, p3, "L1")
    new = make_build(tmp_path, "new", ids, p2, p3, "L2")
    ap = tmp_path / "a.json"
    assert lc.approve(new, ap, old) == "L2"
    assert lc.approve(new, ap, old) == "L2"
    data = json.loads(ap.read_text())["approved"]
    assert [e["lineage"] for e in data] == ["L2", "L2"]
    assert data[0]["version"] == "new" and data[0]["at"]
    assert lc.status(new, old, ap)["approved"] is True


def test_approve_noop_for_live_or_missing_lineage(tmp_path):
    ids, p2, p3 = cloud()
    old = make_build(tmp_path, "old", ids, p2, p3, "L1")
    same = make_build(tmp_path, "same", ids, p2, p3, "L1")
    none = make_build(tmp_path, "none", ids, p2, p3, None)
    ap = tmp_path / "a.json"
    assert lc.approve(same, ap, old) is None
    assert lc.approve(none, ap, old) is None
    assert not ap.exists()
