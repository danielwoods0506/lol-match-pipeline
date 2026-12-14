"""Quality checks: clean synthetic data passes; each kind of corruption is caught."""

import json

import pandas as pd
import pytest

from lolpipe.ingest.storage import RawStore
from lolpipe.quality.checks import kills_match_riot, main, run_checks
from lolpipe.transform.build import build_tables, write_tables
from tests.test_transform import make_match, make_timeline


@pytest.fixture
def tables(tmp_path):
    raw = RawStore(tmp_path / "data")
    rows = []
    for i, (duration, surrender) in enumerate([(1800, False), (16 * 60, True), (8 * 60, True)]):
        mid = f"NA1_{i}"
        raw.save("matches", mid, make_match(mid, duration=duration, surrender=surrender))
        raw.save("timelines", mid, make_timeline(mid, end_minutes=duration / 60))
        rows.append({"match_id": mid, "tier_group": "diamond_master", "seed_tier": "DIAMOND"})
    return build_tables(raw, rows)


def failed(tables):
    return {r.name: r for r in run_checks(tables) if not r.passed}


def test_clean_data_passes(tables):
    assert failed(tables) == {}


def test_duplicate_match_is_caught(tables):
    fm = tables["fact_match"]
    tables["fact_match"] = pd.concat([fm, fm.iloc[[0]]], ignore_index=True)
    assert "unique_match_id" in failed(tables)


def test_missing_minute_is_caught(tables):
    ftm = tables["fact_team_minute"]
    tables["fact_team_minute"] = ftm[~((ftm.match_id == "NA1_0") & (ftm.minute == 1))]
    bad = failed(tables)
    assert "timeline_no_gaps" in bad and bad["timeline_no_gaps"].examples == ["NA1_0"]


def test_wrong_kill_count_is_caught(tables):
    ft = tables["fact_team"]
    ft.loc[(ft.match_id == "NA1_1") & (ft.team_id == 100), "kills"] += 1
    assert failed(tables)["kills_match_riot"].examples == ["NA1_1"]


def test_decreasing_counter_is_caught(tables):
    ftm = tables["fact_team_minute"]
    ftm.loc[(ftm.match_id == "NA1_2") & (ftm.minute == 2), "total_gold"] = 0
    assert "counters_never_decrease" in failed(tables)


def test_missing_player_and_orphan_rows_are_caught(tables):
    fp = tables["fact_participant"]
    tables["fact_participant"] = fp.drop(fp.index[0])
    tables["fact_team"] = tables["fact_team"][tables["fact_team"].match_id != "NA1_2"]
    bad = failed(tables)
    assert "ten_players_two_teams" in bad
    assert "tables_cover_same_matches" in bad


def test_invalid_and_inconsistent_values_are_caught(tables):
    fm = tables["fact_match"]
    fm.loc[0, "queue_id"] = 400
    fm.loc[1, "surrender_before_15"] = True  # already an early surrender
    fp = tables["fact_participant"]
    fp.loc[0, "win"] = not fp.loc[0, "win"]
    bad = failed(tables)
    assert {"valid_match_fields", "surrender_labels_consistent", "wins_agree"} <= set(bad)


def test_timeline_ending_early_is_caught(tables):
    tables["fact_match"].loc[0, "game_duration_s"] += 60
    assert "timeline_reaches_game_end" in failed(tables)


def test_cli_writes_report_and_sets_exit_code(tables, tmp_path):
    out = tmp_path / "processed"
    write_tables(tables, out)
    assert main(["--dir", str(out)]) == 0
    report = json.loads((out / "quality_report.json").read_text())
    assert report["passed"] and report["summary"]["matches"] == 3

    ft = tables["fact_team"]
    ft.loc[0, "towers_destroyed"] = 99
    write_tables(tables, out)
    assert main(["--dir", str(out)]) == 1
    assert main(["--dir", str(tmp_path / "nowhere")]) == 2


def kill_tables(n_matches, diffs):
    """n matches where Riot and timeline kills agree, except the given per-match diffs."""
    ids = [f"NA1_{i}" for i in range(n_matches)]
    riot = pd.DataFrame({"match_id": ids, "team_id": 100, "kills": 10})
    timeline = riot.assign(is_final_frame=True)
    for i, d in enumerate(diffs):
        timeline.loc[i, "kills"] += d
    return {"fact_match": pd.DataFrame({"match_id": ids}), "fact_team": riot,
            "fact_team_minute": timeline}


def test_kills_tolerate_rare_off_by_one():
    result = kills_match_riot(kill_tables(300, [1, -1]))  # 2 of 300 matches, allowed 3
    assert result.failing == 2 and result.allowed == 3 and result.passed


def test_kills_fail_when_mismatches_are_common_or_large():
    assert not kills_match_riot(kill_tables(300, [1] * 10)).passed  # 10 > 1% of 300
    assert not kills_match_riot(kill_tables(300, [3])).passed  # off by more than 2
