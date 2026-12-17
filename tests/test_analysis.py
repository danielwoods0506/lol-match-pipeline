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


# -- analysis 2 -------------------------------------------------------------------------------
import numpy as np  # noqa: E402

from lolpipe.analysis.cli import run_surrender  # noqa: E402
from lolpipe.analysis.logit import fit_logit  # noqa: E402
from lolpipe.analysis.surrender import behind_team_snapshots, surrender_curve  # noqa: E402


def test_fit_logit_recovers_known_coefficients():
    rng = np.random.default_rng(0)
    x = pd.DataFrame({"a": rng.normal(size=20000), "b": rng.normal(size=20000)})
    p = 1 / (1 + np.exp(-(-1.0 + 0.8 * x.a - 0.5 * x.b)))
    y = pd.Series(rng.random(20000) < p)
    fit = fit_logit(x, y).set_index("term")
    assert fit.loc["intercept", "coef"] == pytest.approx(-1.0, abs=0.06)
    assert fit.loc["a", "coef"] == pytest.approx(0.8, abs=0.06)
    assert fit.loc["b", "odds_ratio"] == pytest.approx(np.exp(-0.5), abs=0.04)
    assert (fit.or_low < fit.odds_ratio).all() and (fit.odds_ratio < fit.or_high).all()


def surrender_tables():
    """Game 0: red behind and surrenders at 16:00. Game 1: blue behind, plays on and wins."""
    fm = pd.DataFrame([
        {"match_id": "NA1_0", "tier_group": "gm_challenger", "patch": "16.24",
         "is_remake": False, "surrender_before_15": False, "game_duration_s": 960,
         "ended_in_early_surrender": True, "surrendering_team_id": 200, "winning_team_id": 100},
        {"match_id": "NA1_1", "tier_group": "iron_emerald", "patch": "16.24",
         "is_remake": False, "surrender_before_15": False, "game_duration_s": 2000,
         "ended_in_early_surrender": False, "surrendering_team_id": None, "winning_team_id": 100},
    ])
    rows = []
    for mid, blue14, red14, blue10, red10 in (("NA1_0", 30000, 24000, 20000, 18000),
                                              ("NA1_1", 25000, 28000, 17000, 18000)):
        for team, g14, g10, kills, deaths in ((100, blue14, blue10, 8, 3),
                                              (200, red14, red10, 3, 8)):
            base = {"match_id": mid, "team_id": team, "towers_destroyed": 1, "dragons": 1,
                    "grubs": 0, "kills": kills, "max_player_deaths": deaths}
            rows.append({**base, "minute": 14, "total_gold": g14})
            rows.append({**base, "minute": 10, "total_gold": g10})
    return fm, pd.DataFrame(rows)


def test_behind_team_snapshot():
    snap = behind_team_snapshots(*surrender_tables()).set_index("match_id")
    assert snap.loc["NA1_0", "team_id"] == 200 and snap.loc["NA1_0", "early_surrender"]
    assert snap.loc["NA1_0", "gold_deficit"] == 6000
    assert snap.loc["NA1_0", "gold_trend"] == 4000  # 6k at 14:00 vs 2k at 10:00
    assert snap.loc["NA1_0", "kill_deficit"] == 5
    assert snap.loc["NA1_1", "team_id"] == 100 and not snap.loc["NA1_1", "early_surrender"]
    assert snap.loc["NA1_1", "won"]
    curve = surrender_curve(snap)
    assert int(curve.surrenders.sum()) == 1


def test_run_surrender_writes_results(tmp_path):
    rng = np.random.default_rng(1)
    fm, ftm = surrender_tables()
    fms, ftms = [], []
    for i in range(300):  # enough rows, with varied outcomes, for the models to fit
        f, t = fm.copy(), ftm.copy()
        ids = {m: f"{m}_{i}" for m in ("NA1_0", "NA1_1")}
        f["match_id"], t["match_id"] = f.match_id.map(ids), t.match_id.map(ids)
        f["tier_group"] = rng.choice(["iron_emerald", "diamond_master", "gm_challenger"], 2)
        f["ended_in_early_surrender"] = rng.random(2) < 0.3
        f["surrendering_team_id"] = [200, 100]
        t["total_gold"] = t.total_gold + rng.integers(-2500, 2500, len(t))
        t["kills"] = t.kills + rng.integers(0, 4, len(t))
        t["towers_destroyed"] = rng.integers(0, 3, len(t))
        t["dragons"] = rng.integers(0, 3, len(t))
        t["grubs"] = rng.integers(0, 4, len(t))
        t["max_player_deaths"] = rng.integers(0, 6, len(t))
        fms.append(f)
        ftms.append(t)
    processed = tmp_path / "processed"
    processed.mkdir()
    pd.concat(fms).to_parquet(processed / "fact_match.parquet")
    pd.concat(ftms).to_parquet(processed / "fact_team_minute.parquet")
    out = tmp_path / "results2"
    run_surrender(processed, out, charts=False)
    assert (out / "model_full.csv").exists() and (out / "surrender_curve.csv").exists()
    assert "early surrender" in (out / "summary.md").read_text()


def small_snap(surrenders):
    """100 teams per tier group; `surrenders` of them gave up early in each group."""
    rng = np.random.default_rng(0)
    rows = []
    for group, n in zip(("iron_emerald", "diamond_master", "gm_challenger"), surrenders,
                        strict=True):
        for i in range(100):
            rows.append({"tier_group": group, "early_surrender": i < n, "won": False,
                         "gold_deficit": rng.uniform(0, 7000), "gold_trend": rng.normal(0, 900),
                         **{c: int(rng.integers(0, 5)) for c in (
                             "kill_deficit", "tower_deficit", "dragon_deficit", "grub_deficit",
                             "max_player_deaths")}})
    return pd.DataFrame(rows)


@pytest.mark.parametrize("surrenders, fitted", [
    ((0, 6, 15), []),                                     # the first EUW run: none in one group
    ((0, 45, 50), []),                                    # enough in total, but still none there
    ((10, 12, 15), ["model_gold_tier"]),                  # enough for 3 terms, not for 9
    ((30, 35, 40), ["model_gold_tier", "model_full"]),
])
def test_models_are_left_out_when_the_sample_is_too_small(surrenders, fitted):
    from lolpipe.analysis.surrender import fit_models, summary_markdown, surrender_curve

    snap = small_snap(surrenders)
    models = fit_models(snap)
    assert list(models) == fitted
    text = summary_markdown(snap, surrender_curve(snap), models)
    assert text.count("Not estimated") == 2 - len(fitted)


def test_summary_names_the_server_of_the_games():
    from lolpipe.analysis import stomps

    fm, tm = make_tables(GAMES)
    for t in (fm, tm):
        t["match_id"] = t.match_id.str.replace("NA1_", "EUW1_")
    leads = leads_at(fm, tm)
    results = {"stomp_rates": stomp_rates(leads), "leader_win_curve": leader_win_curve(leads),
               "comeback_rates": comeback_rates(leads),
               "group_difference_tests": pd.DataFrame(
                   [stomps.group_difference_test(leads, t) for t in stomps.THRESHOLDS])}
    assert "ranked solo games (EUW, patches" in stomps.summary_markdown(leads, results)
