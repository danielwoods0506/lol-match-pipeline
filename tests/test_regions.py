"""Multi-server support: settings, collector routing, platform column, region comparison."""

import numpy as np
import pandas as pd
import pytest

from lolpipe.analysis.cli import run_regions
from lolpipe.config import load_settings
from lolpipe.transform.parse import parse_match
from tests.test_transform import make_match


def test_server_presets_route_and_separate_data(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("RIOT_PLATFORM", "na1")
    na = load_settings(require_api_key=False)
    kr = load_settings(require_api_key=False, server="kr")
    euw = load_settings(require_api_key=False, server="euw")
    assert (na.platform, na.data_dir) == ("na1", tmp_path / "data")  # existing layout kept
    assert (kr.platform, kr.region, kr.data_dir) == ("kr", "asia", tmp_path / "data" / "kr")
    assert (euw.platform, euw.region) == ("euw1", "europe")
    with pytest.raises(ValueError):
        load_settings(require_api_key=False, server="oce")


def test_collector_uses_server_routing(monkeypatch, tmp_path):
    from lolpipe.ingest import cli

    seen = {}

    class Client:
        def __init__(self, key, platform, region):
            seen.update(platform=platform, region=region)

    monkeypatch.setenv("RIOT_API_KEY", "test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "RiotClient", Client)
    for name in ("sample_players", "discover_matches", "download_matches"):
        monkeypatch.setattr(cli, name, lambda *a, **k: None)
    assert cli.main(["run", "--server", "kr", "--target-per-group", "5"]) == 0
    assert seen == {"platform": "kr", "region": "asia"}
    assert (tmp_path / "kr" / "collector.sqlite").exists()


def test_platform_column():
    match = make_match("KR_123")
    match["info"]["platformId"] = "KR"
    assert parse_match(match)[0]["platform"] == "kr"
    assert parse_match(make_match("EUW1_9"))[0]["platform"] == "euw1"  # from the ID


def synthetic_server(rng, prefix, n=400):
    """Games with minute 10/14/15 frames, random leads and surrenders, all tier groups."""
    groups = ["iron_emerald", "diamond_master", "gm_challenger"]
    fm, ftm = [], []
    for i in range(n):
        mid = f"{prefix}_{i}"
        lead = int(rng.normal(0, 4000))
        blue_wins = rng.random() < (0.5 + np.clip(lead / 12000, -0.45, 0.45))
        behind = 200 if lead >= 0 else 100
        early = abs(lead) > 3000 and rng.random() < 0.3
        fm.append({"match_id": mid, "tier_group": groups[i % 3], "patch": "16.24",
                   "is_remake": False, "surrender_before_15": False,
                   "game_duration_s": 1000 if early else 1800,
                   "winning_team_id": 100 if blue_wins else 200,
                   "ended_in_surrender": early, "ended_in_early_surrender": early,
                   "surrendering_team_id": behind if early else None})
        for team, gold in ((100, 30000 + lead // 2), (200, 30000 - lead // 2)):
            for minute, scale in ((10, 0.6), (14, 0.95), (15, 1.0)):
                ftm.append({"match_id": mid, "team_id": team, "minute": minute,
                            "total_gold": int(gold * scale), "kills": int(rng.integers(0, 15)),
                            "towers_destroyed": int(rng.integers(0, 4)),
                            "dragons": int(rng.integers(0, 3)), "grubs": int(rng.integers(0, 4)),
                            "max_player_deaths": int(rng.integers(0, 6))})
    return pd.DataFrame(fm), pd.DataFrame(ftm)


def test_run_regions(monkeypatch, tmp_path):
    rng = np.random.default_rng(3)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    for server, folder in (("na", tmp_path / "data"), ("kr", tmp_path / "data" / "kr")):
        fm, ftm = synthetic_server(rng, server.upper())
        (folder / "processed").mkdir(parents=True)
        fm.to_parquet(folder / "processed" / "fact_match.parquet")
        ftm.to_parquet(folder / "processed" / "fact_team_minute.parquet")
    out = tmp_path / "results"
    results = run_regions(["na", "kr"], out, charts=False)
    assert set(results["stomp_rates"].server) == {"na", "kr"}
    assert len(results["surrender_rates"]) == 6
    assert set(results["tier_odds_ratios"].term) == {"gold_deficit_k", "tier_diamond_master",
                                                     "tier_gm_challenger"}
    assert "| NA | KR |" in (out / "summary.md").read_text()
    pooled = results["server_odds_ratios"]
    assert "server_kr" in set(pooled.term) and set(pooled.reference_server) == {"na"}
    with pytest.raises(FileNotFoundError):
        run_regions(["na", "euw"], out, charts=False)
