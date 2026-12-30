"""The Sunday refresh DAG. Runs only where Airflow is importable (`make test-dag`)."""
import itertools
import sys
from pathlib import Path

import pytest

pytest.importorskip("airflow")

DAGS = Path(__file__).resolve().parent.parent / "dags"


@pytest.fixture(scope="module")
def module():
    sys.path.insert(0, str(DAGS))
    try:
        import galaxy_refresh

        yield galaxy_refresh
    finally:
        sys.path.remove(str(DAGS))


@pytest.fixture(scope="module")
def dag(module):
    return module.dag


def test_dag_loads_without_import_errors():
    from airflow.models import DagBag

    bag = DagBag(dag_folder=str(DAGS))
    assert bag.import_errors == {}
    assert "galaxy_refresh" in bag.dags


def test_schedule_and_flags(dag):
    assert dag.schedule == "0 6 * * 0"
    assert dag.catchup is False
    assert dag.max_active_runs == 1


def test_task_order(dag):
    order = ["fetch_dump", "import_dump", "connections", "pipeline", "record_changes", "publish"]
    assert set(dag.task_ids) == set(order)
    for up, down in itertools.pairwise(order):
        assert down in dag.get_task(up).downstream_task_ids
    assert dag.get_task("fetch_dump").upstream_task_ids == set()


def _run_publish(dag, tmp_path, decision: str, rc: int = 0):
    """Run the publish task's bash command with a fake `make` on PATH; return (exit code, make calls)."""
    import os
    import subprocess

    log = tmp_path / "make.log"
    fake = tmp_path / "bin" / "make"
    fake.parent.mkdir(exist_ok=True)
    fake.write_text(
        "#!/bin/sh\n"
        'echo "$*" >> "$MAKE_LOG"\n'
        'if [ "$2" = needs-publish ]; then printf "%s\\n" "$DECISION"; exit "$DECISION_RC"; fi\n'
    )
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{fake.parent}:{os.environ['PATH']}", "MAKE_LOG": str(log),
           "DECISION": decision, "DECISION_RC": str(rc)}
    cmd = dag.get_task("publish").bash_command
    code = subprocess.run(["bash", "-c", cmd], check=False, env=env, cwd=tmp_path).returncode
    return code, log.read_text().splitlines() if log.exists() else []


def test_publish_task_asks_needs_publish(dag):
    cmd = dag.get_task("publish").bash_command
    assert "make -s needs-publish" in cmd and "xcom" not in cmd


@pytest.mark.parametrize("decision", ["publish", "publish-changes"])
def test_publish_task_runs_the_chosen_target(dag, tmp_path, decision):
    code, calls = _run_publish(dag, tmp_path, decision)
    assert code == 0 and calls == ["-s needs-publish", f"-s {decision}"]


def test_publish_task_fails_when_needs_publish_fails(dag, tmp_path):
    code, calls = _run_publish(dag, tmp_path, "", rc=1)
    assert code != 0 and calls == ["-s needs-publish"]


def test_publish_task_fails_on_unexpected_output(dag, tmp_path):
    code, calls = _run_publish(dag, tmp_path, "help")
    assert code != 0 and calls == ["-s needs-publish"]


def test_pipeline_task_retries_once(dag):
    from datetime import timedelta

    task = dag.get_task("pipeline")
    assert task.retries == 1 and task.retry_delay == timedelta(minutes=5)


def test_connections_task_timeout(dag):
    from datetime import timedelta

    assert dag.get_task("connections").execution_timeout == timedelta(hours=48)


def test_pipeline_runs_even_if_connections_failed(dag):
    assert getattr(dag.get_task("pipeline").trigger_rule, "value", None) == "all_done"


def test_connections_task_retries_once(dag):
    from datetime import timedelta

    task = dag.get_task("connections")
    assert task.retries == 1 and task.retry_delay == timedelta(minutes=5)


def test_connections_paused_while_the_first_run_is_done_in_nightly_batches(module, dag):
    # Flip WEEKLY_CONNECTIONS to True once `make connections HOURS=n` has finished every mention.
    assert module.WEEKLY_CONNECTIONS is False
    cmd = dag.get_task("connections").bash_command
    assert "make" not in cmd and "paused" in cmd
