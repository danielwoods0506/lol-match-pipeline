import tomllib
from pathlib import Path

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


def test_compose_mounts_the_dag_folder_and_data():
    compose = (ROOT / "docker-compose.yml").read_text()
    assert "./airflow/dags:/opt/airflow/dags" in compose
    assert "./data:/opt/lolpipe/data" in compose
    assert "127.0.0.1:8080:8080" in compose  # UI not exposed beyond this computer


def test_every_step_targets_the_chosen_server():
    for step in STEPS:
        assert "--server {{ params.server }}" in step.command, step.task_id
