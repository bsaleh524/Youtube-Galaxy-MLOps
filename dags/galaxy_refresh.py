"""Weekly refresh: fetch the Wikitubia dump, import it, label connections, run the pipeline, record the
Data changes entry, then publish. Thin on purpose: every step is a `make` target.

Imports only Airflow and the standard library (Airflow has its own venv).
"""
from datetime import datetime, timedelta
from pathlib import Path

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

REPO = str(Path(__file__).resolve().parent.parent)

# The first full connections run (~32 h) is being done by hand in nightly batches
# (`caffeinate -i make connections HOURS=8`). Until it finishes, the Sunday run skips the step so it
# can't take over the Mac or publish lists nobody has reviewed. Set to True afterwards: weekly runs
# then only label new or changed mentions.
WEEKLY_CONNECTIONS = False


# `needs-publish` reads the live manifest and prints `publish` (the newest gate-passed build is newer
# than what is live) or `publish-changes`. It fails when the server can't be read: no guessing.
PUBLISH_CMD = """\
target=$(make -s needs-publish) || exit 1
case "$target" in
  publish|publish-changes) exec make -s "$target" ;;
  *) echo "needs-publish printed an unexpected target: '$target'" >&2; exit 1 ;;
esac
"""


def _make(task_id: str, target: str, **kwargs) -> BashOperator:
    return BashOperator(task_id=task_id, bash_command=f"make -s {target}", cwd=REPO, **kwargs)


with DAG(
    dag_id="galaxy_refresh",
    schedule="0 6 * * 0",  # Sunday 06:00 local
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    tags=["galaxy"],
) as dag:
    fetch_dump = _make("fetch_dump", "fetch-dump")
    import_dump = _make("import_dump", "import-dump")
    # Labels creator-page mentions with the local AI: a first full run takes ~32 h (and may start on
    # a Sunday), later runs only label new mentions. Labels are cached as it goes, so a retry resumes
    # where it stopped and is cheap. If it still fails, `pipeline` runs anyway (trigger_rule below).
    connections_kwargs = {
        "execution_timeout": timedelta(hours=48), "retries": 1, "retry_delay": timedelta(minutes=5)
    }
    connections = (
        _make("connections", "connections", **connections_kwargs)
        if WEEKLY_CONNECTIONS
        else BashOperator(
            task_id="connections",
            bash_command='echo "connections paused (WEEKLY_CONNECTIONS = False in the DAG)"',
            cwd=REPO, **connections_kwargs,
        )
    )
    # A failing quality gate exits non-zero, which stops the run (no changes entry, no publish).
    # A rerun from the same inputs fails again (it never "skips" a failed build).
    # One retry as a backstop for a flaky step (embeddings are cached, so a retry is cheap).
    # all_done: a connections failure must not block the weekly refresh (the site keeps the last good list).
    pipeline = _make(
        "pipeline", "pipeline",
        retries=1, retry_delay=timedelta(minutes=5), trigger_rule="all_done",
    )
    record_changes = _make("record_changes", "record-changes")
    publish = BashOperator(task_id="publish", bash_command=PUBLISH_CMD, cwd=REPO)

    fetch_dump >> import_dump >> connections >> pipeline >> record_changes >> publish
