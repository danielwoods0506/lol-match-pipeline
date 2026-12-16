"""The pipeline as data: steps, commands and order, independent of any scheduler.

The Airflow DAG (airflow/dags/lol_pipeline.py) is a thin wrapper that turns these steps into
tasks, so the order and commands are unit-tested without installing Airflow.
Commands may contain Jinja placeholders ({{ params.x }}) that Airflow fills in.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    task_id: str
    command: str
    doc: str
    upstream: tuple[str, ...] = ()
    retries: int = 1


# A run triggered by hand can have no logical date, and then Airflow doesn't define `ds`.
RUN_DATE = "(dag_run.logical_date or dag_run.run_after).strftime('%Y-%m-%d')"

STEPS: tuple[Step, ...] = (
    Step("collect",
         "lolpipe-collect run --server {{ params.server }} "
         "--add-per-group {{ params.add_per_group }} "
         f"--since {{{{ macros.ds_add({RUN_DATE}, -params.lookback_days) }}}}",
         "Download new ranked matches per tier group (resumable). Fails fast on an expired key.",
         retries=0),
    Step("transform", "lolpipe-transform --server {{ params.server }}",
         "Rebuild the Parquet fact tables from all raw downloads.", ("collect",)),
    Step("quality", "lolpipe-quality --server {{ params.server }}",
         "12 data-quality checks; a failure stops the run before anything is loaded.",
         ("transform",), retries=0),
    Step("load", "lolpipe-load --server {{ params.server }}",
         "Upsert the tables into the Postgres warehouse and refresh the views.", ("quality",)),
    Step("analyze_stomps", "lolpipe-analyze stomps --server {{ params.server }}",
         "Analysis 1: one-sided games at 15:00.", ("load",)),
    Step("analyze_surrender", "lolpipe-analyze surrender --server {{ params.server }}",
         "Analysis 2: early-surrender patterns.", ("load",)),
)

DEFAULT_PARAMS = {"server": "na", "add_per_group": 300, "lookback_days": 14}


def execution_order(steps: tuple[Step, ...] = STEPS) -> list[str]:
    """Topological order of the steps; raises on unknown dependencies or cycles."""
    by_id = {s.task_id: s for s in steps}
    for s in steps:
        unknown = set(s.upstream) - by_id.keys()
        if unknown:
            raise ValueError(f"{s.task_id} depends on unknown steps {sorted(unknown)}")
    done: list[str] = []
    remaining = dict(by_id)
    while remaining:
        ready = [t for t, s in remaining.items() if set(s.upstream) <= set(done)]
        if not ready:
            raise ValueError(f"dependency cycle among {sorted(remaining)}")
        for t in ready:
            done.append(t)
            del remaining[t]
    return done
