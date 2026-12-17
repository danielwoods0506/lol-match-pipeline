import tomllib
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from lolpipe.orchestration import STEPS, Step, execution_order

ROOT = Path(__file__).resolve().parents[1]


def test_pipeline_order():
    order = execution_order()
    assert order[:4] == ["collect", "transform", "quality", "load"]
    assert set(order[4:]) == {"analyze_stomps", "analyze_surrender"}


def test_quality_gate_sits_between_transform_and_load():
    by_id = {s.task_id: s for s in STEPS}
    assert by_id["quality"].upstream == ("transform",)
    assert by_id["load"].upstream == ("quality",)
    assert by_id["quality"].retries == 0  # a failed check should not be retried blindly


def test_every_command_is_an_installed_script():
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
    for step in STEPS:
        assert step.command.split()[0] in scripts, step.task_id


def test_bad_graphs_are_rejected():
    with pytest.raises(ValueError, match="unknown"):
        execution_order((Step("a", "x", "", ("missing",)),))
    with pytest.raises(ValueError, match="cycle"):
        execution_order((Step("a", "x", "", ("b",)), Step("b", "x", "", ("a",))))


def test_compose_mounts_the_dag_folder_and_a_data_volume():
    compose = (ROOT / "docker-compose.yml").read_text()
    assert "./airflow/dags:/opt/airflow/dags" in compose
    assert "lolpipe-data:/opt/lolpipe/data" in compose
    assert "- ./data:" not in compose  # SQLite is unreliable on a mounted Windows folder
    assert "127.0.0.1:8080:8080" in compose  # UI not exposed beyond this computer


def test_every_step_targets_the_chosen_server():
    for step in STEPS:
        assert "--server {{ params.server }}" in step.command, step.task_id


@pytest.mark.parametrize("logical_date", [None, datetime(2026, 12, 16, 11)])
def test_collect_start_date_with_and_without_a_logical_date(logical_date):
    """Airflow 3 leaves out `ds` when a run triggered by hand has no logical date."""
    jinja2 = pytest.importorskip("jinja2")

    def ds_add(ds, days):
        return (datetime.strptime(ds, "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d")

    collect = next(s for s in STEPS if s.task_id == "collect")
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    command = env.from_string(collect.command).render(
        params=SimpleNamespace(server="euw", add_per_group=100, lookback_days=14),
        macros=SimpleNamespace(ds_add=ds_add),
        dag_run=SimpleNamespace(logical_date=logical_date, run_after=datetime(2026, 12, 16, 12)))
    assert command == "lolpipe-collect run --server euw --add-per-group 100 --since 2026-12-02"


def test_dag_has_no_schedule_unless_asked():
    dag = (ROOT / "airflow" / "dags" / "lol_pipeline.py").read_text()
    assert 'schedule=os.environ.get("LOLPIPE_SCHEDULE") or None' in dag
