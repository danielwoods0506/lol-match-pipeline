import math

import pandas as pd
import pytest

from lolpipe.analysis.cli import run_stomps
from lolpipe.analysis.stats import chi2_sf_even_df, chi_square_independence, wilson_interval
from lolpipe.analysis.stomps import comeback_rates, leader_win_curve, leads_at, stomp_rates


def test_wilson_interval_known_value():
    lo, hi = wilson_interval(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    assert wilson_interval(0, 10)[0] == 0.0
    assert math.isnan(wilson_interval(0, 0)[0])


def test_chi_square():
    assert chi2_sf_even_df(3.0, 2) == pytest.approx(math.exp(-1.5))
    same = pd.DataFrame([[50, 50], [50, 50], [50, 50]])
    stat, df, p = chi_square_independence(same)
    assert stat == 0 and df == 2 and p == pytest.approx(1.0)
    different = pd.DataFrame([[90, 10], [50, 50], [10, 90]])
    assert chi_square_independence(different)[2] < 1e-6


def make_tables(games):
    """games: list of (tier_group, blue_gold_at_15, red_gold_at_15, winner, remake)."""
    fm_rows, tm_rows = [], []
    for i, (group, blue, red, winner, remake) in enumerate(games):
        mid = f"NA1_{i}"
        fm_rows.append({"match_id": mid, "tier_group": group, "patch": "16.24",
                        "winning_team_id": winner, "is_remake": remake,
                        "ended_in_surrender": False, "ended_in_early_surrender": False})
        for team, gold in ((100, blue), (200, red)):
            tm_rows.append({"match_id": mid, "team_id": team, "minute": 15,
                            "total_gold": gold, "is_final_frame": False})
            tm_rows.append({"match_id": mid, "team_id": team, "minute": 14,
                            "total_gold": gold - 1000, "is_final_frame": False})
    return pd.DataFrame(fm_rows), pd.DataFrame(tm_rows)


GAMES = [
    ("iron_emerald", 30000, 24000, 100, False),   # blue +6k, blue wins
    ("iron_emerald", 25000, 31000, 100, False),   # red +6k, blue comes back
    ("iron_emerald", 28000, 27500, 200, False),   # blue +0.5k, red wins
    ("diamond_master", 27000, 27000, 100, False),  # even: blue counts as leader, wins
    ("gm_challenger", 26000, 35000, 200, False),  # red +9k, red wins
    ("gm_challenger", 40000, 20000, 100, True),   # remake: excluded
]


def test_leads_at_minute_15():
    leads = leads_at(*make_tables(GAMES)).set_index("match_id")
    assert len(leads) == 5  # remake dropped
    assert leads.loc["NA1_0", "gold_diff"] == 6000 and leads.loc["NA1_0", "leader_won"]
    assert leads.loc["NA1_1", "leader_team_id"] == 200 and not leads.loc["NA1_1", "leader_won"]
    assert leads.loc["NA1_4", "abs_lead"] == 9000


def test_rates_curve_and_comebacks():
    leads = leads_at(*make_tables(GAMES))
    rates = stomp_rates(leads).set_index(["tier_group", "threshold"])
    assert rates.loc[("iron_emerald", 5000), "stomps"] == 2
    assert rates.loc[("iron_emerald", 5000), "rate"] == pytest.approx(2 / 3)
    assert rates.loc[("gm_challenger", 8000), "stomps"] == 1

    curve = leader_win_curve(leads)
    iron_6k = curve[(curve.tier_group == "iron_emerald") & (curve.lead_bin == "6–8k")]
    assert int(iron_6k.games.iloc[0]) == 2 and iron_6k.win_rate.iloc[0] == 0.5

    comeback = comeback_rates(leads).set_index("tier_group")
    assert comeback.loc["iron_emerald", "comebacks"] == 1
    assert comeback.loc["gm_challenger", "comebacks"] == 0


def test_run_stomps_writes_results(tmp_path):
    fm, ftm = make_tables(GAMES * 20)
    processed = tmp_path / "processed"
    processed.mkdir()
    fm.to_parquet(processed / "fact_match.parquet")
    ftm.to_parquet(processed / "fact_team_minute.parquet")
    out = tmp_path / "results"
    run_stomps(processed, out, charts=False)
    assert (out / "stomp_rates.csv").exists() and (out / "leader_win_curve.csv").exists()
    assert "one-sided games at 15 minutes" in (out / "summary.md").read_text()
