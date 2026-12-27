"""The Sunday refresh DAG. Runs only where Airflow is importable (`make test-dag`)."""
import itertools
import json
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
    order = ["fetch_dump", "import_dump", "pipeline", "record_changes", "publish"]
    assert set(dag.task_ids) == set(order)
    for up, down in itertools.pairwise(order):
        assert down in dag.get_task(up).downstream_task_ids
    assert dag.get_task("fetch_dump").upstream_task_ids == set()


def test_publish_target(module):
    skipped = json.dumps({"skipped": True, "seconds": {}})
    built = json.dumps({"skipped": False, "seconds": {"build": 1.0}})
    assert module.publish_target(skipped) == "publish-changes"
    assert module.publish_target(built) == "publish"
    assert module.publish_target(None) == "publish-changes"
    assert module.publish_target("not json") == "publish-changes"


def test_publish_task_renders_the_target(dag):
    task = dag.get_task("publish")
    skipped = json.dumps({"skipped": True, "seconds": {}})

    class TI:
        def xcom_pull(self, task_ids=None, **_):
            assert task_ids == "pipeline"
            return skipped

    rendered = task.render_template(task.bash_command, {"ti": TI(), **{
        k: v for k, v in dag.user_defined_macros.items()}})
    assert rendered.endswith("make -s publish-changes")


def test_pipeline_task_retries_once(dag):
    from datetime import timedelta

    task = dag.get_task("pipeline")
    assert task.retries == 1 and task.retry_delay == timedelta(minutes=5)
