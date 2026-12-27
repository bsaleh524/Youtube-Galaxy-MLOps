#!/usr/bin/env bash
# Run Airflow locally (API server + scheduler + dag processor + triggerer) with SQLite.
# The admin password is printed on first start and saved in
# data/airflow/simple_auth_manager_passwords.json.generated
set -euo pipefail
cd "$(dirname "$0")/.."

export AIRFLOW_HOME="$PWD/data/airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__CORE__DEFAULT_TIMEZONE=system  # so "Sunday 06:00" is local time, not UTC
mkdir -p "$AIRFLOW_HOME"
# standalone launches its components as `airflow ...` subprocesses, so the venv must be on PATH.
export PATH="$PWD/.venv-airflow/bin:$PATH"
exec airflow standalone
