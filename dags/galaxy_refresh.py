"""Weekly refresh: fetch the Wikitubia dump, import it, run the pipeline, record the
Data changes entry, then publish. Thin on purpose: every step is a `make` target.

Imports only Airflow and the standard library (Airflow has its own venv).
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

REPO = str(Path(__file__).resolve().parent.parent)


def publish_target(summary: str | None) -> str:
    """`publish` if the pipeline built a new version, else `publish-changes`.

    `summary` is the last stdout line of `pipeline.run`: {"skipped": bool, "seconds": {...}}.
    Anything unreadable falls back to the safe, changes-only publish.
    """
    try:
        built = json.loads(summary or "")["skipped"] is False
    except (ValueError, KeyError, TypeError):
        built = False
    return "publish" if built else "publish-changes"


def _make(task_id: str, target: str, **kwargs) -> BashOperator:
    return BashOperator(task_id=task_id, bash_command=f"make -s {target}", cwd=REPO, **kwargs)


with DAG(
    dag_id="galaxy_refresh",
    schedule="0 6 * * 0",  # Sunday 06:00 local
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    user_defined_macros={"publish_target": publish_target},
    tags=["galaxy"],
) as dag:
    fetch_dump = _make("fetch_dump", "fetch-dump")
    import_dump = _make("import_dump", "import-dump")
    # A failing quality gate exits non-zero, which stops the run (no changes entry, no publish).
    # The last stdout line (the JSON summary) becomes this task's XCom.
    # One retry as a backstop for a flaky step (embeddings are cached, so a retry is cheap).
    pipeline = _make("pipeline", "pipeline", do_xcom_push=True, retries=1, retry_delay=timedelta(minutes=5))
    record_changes = _make("record_changes", "record-changes")
    publish = BashOperator(
        task_id="publish",
        bash_command="make -s {{ publish_target(ti.xcom_pull(task_ids='pipeline')) }}",
        cwd=REPO,
    )

    fetch_dump >> import_dump >> pipeline >> record_changes >> publish
