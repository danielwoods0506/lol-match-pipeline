"""Analysis 1: how often is a game already one-sided at 15 minutes, and does the lead hold?

    lolpipe-analyze stomps            # writes results/analysis1/{*.csv,*.png,summary.md}

Sample: non-remake games that reached minute 15 (games that ended earlier have no 15:00
frame). Gold lead = team gold difference at the 15:00 timeline frame.
"""

from __future__ import annotations

import pandas as pd

from lolpipe.analysis.stats import chi_square_independence, wilson_interval
from lolpipe.config import public_patch_name

GROUP_ORDER = ["iron_emerald", "diamond_master", "gm_challenger"]
GROUP_LABELS = {"iron_emerald": "Iron–Emerald", "diamond_master": "Diamond–Master",
                "gm_challenger": "GM–Challenger"}
THRESHOLDS = (3000, 5000, 8000)
LEAD_BINS = [0, 1000, 2000, 3000, 4000, 5000, 6000, 8000, float("inf")]


def leads_at(fact_match: pd.DataFrame, fact_team_minute: pd.DataFrame,
             minute: int = 15) -> pd.DataFrame:
    """One row per match: gold lead at `minute`, who led, and whether the leader won."""
    frame = fact_team_minute[fact_team_minute.minute == minute]
    gold = frame.pivot_table(index="match_id", columns="team_id", values="total_gold")
    gold = gold.dropna().rename(columns={100: "blue_gold", 200: "red_gold"})
    played = fact_match.loc[~fact_match.is_remake,
                            ["match_id", "tier_group", "patch", "winning_team_id",
                             "ended_in_surrender", "ended_in_early_surrender"]]
    df = played.merge(gold, left_on="match_id", right_index=True)
    df["gold_diff"] = df.blue_gold - df.red_gold
    df["abs_lead"] = df.gold_diff.abs()
    df["lead_share"] = df.abs_lead / (df.blue_gold + df.red_gold)
    df["leader_team_id"] = (df.gold_diff >= 0).map({True: 100, False: 200})
    df["leader_won"] = df.leader_team_id == df.winning_team_id
    return df.reset_index(drop=True)


def stomp_rates(leads: pd.DataFrame, thresholds=THRESHOLDS) -> pd.DataFrame:
    """Share of games with |lead at 15| >= threshold, per tier group, with 95% CI."""
    rows = []
    for group in GROUP_ORDER:
        g = leads[leads.tier_group == group]
        for t in thresholds:
            k = int((g.abs_lead >= t).sum())
            lo, hi = wilson_interval(k, len(g))
            rows.append({"tier_group": group, "threshold": t, "games": len(g), "stomps": k,
                         "rate": k / len(g) if len(g) else float("nan"),
                         "ci_low": lo, "ci_high": hi})
    return pd.DataFrame(rows)


def leader_win_curve(leads: pd.DataFrame, bins=LEAD_BINS) -> pd.DataFrame:
    """Win rate of the team ahead at 15, by size of the lead, per tier group, with 95% CI."""
    labels = [_bin_label(lo, hi) for lo, hi in zip(bins[:-1], bins[1:], strict=True)]
    df = leads.assign(lead_bin=pd.cut(leads.abs_lead, bins, right=False, labels=labels))
    rows = []
    for (group, bin_), g in df.groupby(["tier_group", "lead_bin"], observed=True):
        k = int(g.leader_won.sum())
        lo, hi = wilson_interval(k, len(g))
        rows.append({"tier_group": group, "lead_bin": bin_, "games": len(g), "leader_wins": k,
                     "win_rate": k / len(g), "ci_low": lo, "ci_high": hi})
    out = pd.DataFrame(rows)
    out["lead_bin"] = pd.Categorical(out.lead_bin, categories=labels, ordered=True)
    out["tier_group"] = pd.Categorical(out.tier_group, categories=GROUP_ORDER, ordered=True)
    return out.sort_values(["tier_group", "lead_bin"]).reset_index(drop=True)


def comeback_rates(leads: pd.DataFrame, min_lead: int = 5000) -> pd.DataFrame:
    """How often the team behind by >= min_lead at 15 still won."""
    rows = []
    for group in GROUP_ORDER:
        g = leads[(leads.tier_group == group) & (leads.abs_lead >= min_lead)]
        k = int((~g.leader_won).sum())
        lo, hi = wilson_interval(k, len(g))
        rows.append({"tier_group": group, "min_lead": min_lead, "games": len(g),
                     "comebacks": k, "rate": k / len(g) if len(g) else float("nan"),
                     "ci_low": lo, "ci_high": hi})
    return pd.DataFrame(rows)


def group_difference_test(leads: pd.DataFrame, threshold: int = 5000) -> dict:
    """Chi-square test: does the stomp rate at `threshold` differ between tier groups?"""
    table = pd.crosstab(leads.tier_group, leads.abs_lead >= threshold).reindex(GROUP_ORDER)
    stat, df, p = chi_square_independence(table)
    return {"threshold": threshold, "chi_square": stat, "df": df, "p_value": p}


def gold_scale(leads: pd.DataFrame) -> pd.DataFrame:
    """Median total gold at 15 and median lead, per group (is a 5k lead comparable?)."""
    total = leads.blue_gold + leads.red_gold
    return (leads.assign(total_gold=total)
            .groupby("tier_group")
            .agg(games=("match_id", "size"), median_total_gold=("total_gold", "median"),
                 median_abs_lead=("abs_lead", "median"),
                 median_lead_share=("lead_share", "median"))
            .reindex(GROUP_ORDER).reset_index())


def _bin_label(lo: float, hi: float) -> str:
    return f"{int(lo / 1000)}k+" if hi == float("inf") else f"{int(lo / 1000)}–{int(hi / 1000)}k"


def summary_markdown(leads: pd.DataFrame, results: dict[str, pd.DataFrame]) -> str:
    """Numbers-first summary for results/analysis1/summary.md (generated, not hand-edited)."""
    rates = results["stomp_rates"]
    curve = results["leader_win_curve"]
    comeback = results["comeback_rates"]
    tests = results["group_difference_tests"]

    def pct(x):
        return f"{x * 100:.1f}%"

    platforms = sorted(leads.match_id.str.split("_").str[0].unique())
    servers = ", ".join(p.rstrip("1") for p in platforms)  # NA1 -> NA, EUW1 -> EUW

    lines = [
        "# Analysis 1: one-sided games at 15 minutes",
        "",
        f"Sample: {len(leads):,} ranked solo games ({servers}, patches "
        f"{', '.join(public_patch_name(p) for p in sorted(leads.patch.unique()))}; API game "
        f"versions {', '.join(sorted(leads.patch.unique()))}) that reached 15:00, "
        "remakes excluded.",
        "Lead = team gold difference at the 15:00 timeline frame. Intervals are 95% Wilson.",
        "",
        "## Share of games with a lead of at least X at 15:00",
        "",
        "| Tier group | Games | ≥ 3k | ≥ 5k | ≥ 8k |",
        "|---|---|---|---|---|",
    ]
    for group in GROUP_ORDER:
        g = rates[rates.tier_group == group].set_index("threshold")
        cells = [f"{pct(g.rate[t])} ({pct(g.ci_low[t])}–{pct(g.ci_high[t])})" for t in THRESHOLDS]
        lines.append(f"| {GROUP_LABELS[group]} | {int(g.games.iloc[0]):,} | " + " | ".join(cells)
                     + " |")
    lines += ["", "Chi-square test of equal rates across the three groups:", ""]
    for _, row in tests.iterrows():
        lines.append(f"- ≥ {int(row.threshold) // 1000}k: χ² = {row.chi_square:.2f}, "
                     f"df = {int(row.df)}, p = {row.p_value:.3f}")
    lines += ["", "## Win rate of the team ahead, by size of lead", "",
              "| Lead at 15:00 | " + " | ".join(GROUP_LABELS[g] for g in GROUP_ORDER) + " |",
              "|---|---|---|---|"]
    for bin_ in curve.lead_bin.cat.categories:
        cells = []
        for group in GROUP_ORDER:
            r = curve[(curve.tier_group == group) & (curve.lead_bin == bin_)]
            cells.append(f"{pct(r.win_rate.iloc[0])} (n={int(r.games.iloc[0])})" if len(r)
                         else "–")
        lines.append(f"| {bin_} | " + " | ".join(cells) + " |")
    lines += ["", "## Comebacks from 5k+ behind", "",
              "| Tier group | Games behind 5k+ | Comebacks | Rate |", "|---|---|---|---|"]
    for _, r in comeback.iterrows():
        lines.append(f"| {GROUP_LABELS[r.tier_group]} | {int(r.games)} | {int(r.comebacks)} | "
                     f"{pct(r.rate)} ({pct(r.ci_low)}–{pct(r.ci_high)}) |")
    return "\n".join(lines) + "\n"
