"""Airflow DAG: collect -> transform -> quality gate -> load -> analyses.

Runs inside the Docker image from docker/airflow.Dockerfile, where the lolpipe commands are
installed. Steps and their order come from lolpipe.orchestration.

Trigger it from the Airflow UI (http://localhost:8080). Each run adds `add_per_group` new matches
per tier group from the last `lookback_days` days.

It has no schedule by default, because development keys expire every 24 hours and Airflow starts
a run as soon as a scheduled DAG is switched on. With a personal API key, set
LOLPIPE_SCHEDULE=@daily in .env.
"""

from __future__ import annotations

import os

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG, Param

from lolpipe.config import SERVERS
from lolpipe.orchestration import DEFAULT_PARAMS, STEPS

PROJECT_DIR = os.environ.get("LOLPIPE_PROJECT_DIR", "/opt/lolpipe")

with DAG(
    dag_id="lol_match_pipeline",
    description="Riot API -> Parquet -> quality gate -> Postgres -> analyses",
    schedule=os.environ.get("LOLPIPE_SCHEDULE") or None,
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    doc_md=__doc__,
    tags=["lol", "riot-api"],
    params={
        "server": Param(DEFAULT_PARAMS["server"], type="string", enum=sorted(SERVERS),
                        description="Riot server: na, kr or euw"),
        "add_per_group": Param(DEFAULT_PARAMS["add_per_group"], type="integer", minimum=1,
                               description="New matches to download per tier group"),
        "lookback_days": Param(DEFAULT_PARAMS["lookback_days"], type="integer", minimum=1,
                               description="Only games from the last N days"),
    },
    default_args={"retry_delay": pendulum.duration(minutes=5)},
) as dag:
    tasks = {
        step.task_id: BashOperator(
            task_id=step.task_id,
            bash_command=step.command,
            cwd=PROJECT_DIR,
            retries=step.retries,
            doc_md=step.doc,
        )
        for step in STEPS
    }
    for step in STEPS:
        for upstream in step.upstream:
            tasks[upstream] >> tasks[step.task_id]
