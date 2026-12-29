import json

import pytest

from pipeline.run import current_inputs, run
from pipeline.snapshot import write_snapshot


def setup(tmp_path):
    recs = [{"id": "fandom_1", "title": "A", "description": "", "thumbnail": None, "youtube_url": None, "url": "u"}]
    write_snapshot(recs, tmp_path / "raw", "test")
    model = tmp_path / "model" / "galaxy"
    model.mkdir(parents=True)
    (model / "model.json").write_text(json.dumps({"fit_run_id": "fit1"}))


def record_build(tmp_path, name="20261118-000000-aaaaaaaa"):
    b = tmp_path / "artifacts" / "galaxy" / name
    b.mkdir(parents=True)
    (b / "manifest.json").write_text(json.dumps({"inputs": current_inputs(tmp_path)}))


def test_current_inputs_includes_connections(tmp_path):
    setup(tmp_path)
    assert current_inputs(tmp_path)["connections_sha256"] is None
    f = tmp_path / "connections" / "current.json"
    f.parent.mkdir()
    f.write_text('{"edges": []}')
    first = current_inputs(tmp_path)["connections_sha256"]
    assert first
    f.write_text('{"edges": [1]}')
    assert current_inputs(tmp_path)["connections_sha256"] != first


def steps(calls):
    return [(n, lambda argv, n=n: calls.append(n) or 0) for n in ("embed", "cluster", "build")]


def test_runs_all_steps_when_never_built(tmp_path):
    setup(tmp_path)
    calls = []
    out = run(tmp_path, steps(calls), log=lambda s: None)
    assert calls == ["embed", "cluster", "build"] and out["skipped"] is False


def test_skips_when_inputs_unchanged(tmp_path):
    setup(tmp_path)
    record_build(tmp_path)
    write_gate(tmp_path, "20261118-000000-aaaaaaaa", passed=True)
    calls, logs = [], []
    out = run(tmp_path, steps(calls), log=logs.append)
    assert calls == [] and out["skipped"] is True and "nothing changed" in logs[0]


@pytest.mark.parametrize("change", ["names", "refit", "snapshot"])
def test_reruns_when_an_input_changes(tmp_path, change):
    setup(tmp_path)
    record_build(tmp_path)
    if change == "names":
        (tmp_path / "cluster_names.json").write_text('{"c001": "Mine"}')
    elif change == "refit":
        (tmp_path / "model" / "galaxy" / "model.json").write_text(json.dumps({"fit_run_id": "fit2"}))
    else:
        recs = [{"id": "fandom_2", "title": "B", "description": "", "thumbnail": None, "youtube_url": None, "url": "u"}]
        write_snapshot(recs, tmp_path / "raw", "test")
    calls = []
    assert run(tmp_path, steps(calls), log=lambda s: None)["skipped"] is False and len(calls) == 3


def test_force_and_failing_step(tmp_path):
    setup(tmp_path)
    record_build(tmp_path)
    write_gate(tmp_path, "20261118-000000-aaaaaaaa", passed=True)
    calls = []
    assert run(tmp_path, steps(calls), force=True, log=lambda s: None)["skipped"] is False
    with pytest.raises(SystemExit, match="cluster failed"):
        run(tmp_path, [("embed", lambda a: 0), ("cluster", lambda a: 2)], force=True, log=lambda s: None)


def test_run_steps_include_evaluate_and_gate():
    from pipeline.run import STEP_NAMES

    assert STEP_NAMES == ["embed", "cluster", "build", "evaluate", "gate"]


def test_main_steps_are_one_subprocess_each():
    import sys
    from types import SimpleNamespace

    from pipeline.run import STEP_NAMES, subprocess_steps

    seen = []

    def fake_runner(cmd):
        seen.append(cmd)
        return SimpleNamespace(returncode=len(seen) - 1)  # 0 for the first step, then 1, 2...

    steps = subprocess_steps(fake_runner)
    assert [n for n, _ in steps] == STEP_NAMES
    codes = [fn([]) for _, fn in steps]
    assert seen == [[sys.executable, "-m", f"pipeline.{m}"] for m in
                    ("embed", "cluster", "build_artifacts", "evaluate", "gate")]
    assert codes == [0, 1, 2, 3, 4]  # exit codes propagate


# ---------------------------------------------------------------- a failed gate must never turn into a skip

def write_gate(tmp_path, version, passed):
    d = tmp_path / "runs" / f"eval-{version}"
    d.mkdir(parents=True, exist_ok=True)
    checks = [{"name": "recall", "passed": passed}]
    (d / "gate.json").write_text(json.dumps({"version": version, "passed": passed, "checks": checks}))


def test_rerun_after_failed_gate_is_not_a_green_skip(tmp_path):
    setup(tmp_path)
    v = "20261118-000000-aaaaaaaa"
    record_build(tmp_path, v)
    write_gate(tmp_path, v, passed=False)
    calls = []
    with pytest.raises(SystemExit, match=f"last build from these inputs \\({v}\\) did not pass the gate"):
        run(tmp_path, steps(calls), log=lambda s: None)
    assert calls == []


def test_rerun_with_no_gate_result_is_not_a_green_skip(tmp_path):
    setup(tmp_path)
    record_build(tmp_path)
    with pytest.raises(SystemExit, match="did not pass the gate"):
        run(tmp_path, steps([]), log=lambda s: None)


def test_skips_when_matching_build_passed_gate(tmp_path):
    setup(tmp_path)
    v = "20261118-000000-aaaaaaaa"
    record_build(tmp_path, v)
    write_gate(tmp_path, v, passed=True)
    assert run(tmp_path, steps([]), log=lambda s: None)["skipped"] is True


def test_force_rebuilds_after_failed_gate(tmp_path):
    setup(tmp_path)
    v = "20261118-000000-aaaaaaaa"
    record_build(tmp_path, v)
    write_gate(tmp_path, v, passed=False)
    calls = []
    assert run(tmp_path, steps(calls), force=True, log=lambda s: None)["skipped"] is False and len(calls) == 3


def test_held_layout_build_points_at_approve_layout(tmp_path):
    setup(tmp_path)
    v = "20261118-000000-aaaaaaaa"
    record_build(tmp_path, v)
    d = tmp_path / "runs" / f"eval-{v}"
    d.mkdir(parents=True)
    checks = [{"name": "silhouette", "passed": True}, {"name": "layout", "passed": False}]
    (d / "gate.json").write_text(json.dumps({"version": v, "passed": False, "checks": checks}))
    with pytest.raises(SystemExit, match="make approve-layout"):
        run(tmp_path, steps([]), log=lambda s: None)
