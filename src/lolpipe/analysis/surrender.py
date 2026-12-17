"""Analysis 2: when a team is behind, what goes with surrendering early (15:00–20:00)?

    lolpipe-analyze surrender         # writes results/analysis2/

Unit: the team behind in gold at 14:00, one per game, in games that reached 15:00 (the first
normal surrender vote). Outcome: that team ended the game by surrendering between 15:00 and
20:00. Every feature is taken at 14:00, before any vote, so nothing from after the decision
leaks into the model. 97% of early surrenders in the data come from the team behind at 14:00.
"""

from __future__ import annotations

import pandas as pd

from lolpipe.analysis.logit import fit_logit
from lolpipe.analysis.stats import wilson_interval
from lolpipe.analysis.stomps import GROUP_LABELS, GROUP_ORDER

SNAPSHOT_MINUTE = 14
DEFICIT_BINS = [0, 1000, 2000, 3000, 4000, 5000, 6000, 8000, float("inf")]
EVENTS_PER_TERM = 10  # common rule of thumb for a stable logistic regression
BASE_TERMS = ["gold_deficit_k", "tier_diamond_master", "tier_gm_challenger"]
FEATURES = {
    "gold_deficit_k": "Gold deficit (per 1k)",
    "gold_trend_k": "Deficit grew since 10:00 (per 1k)",
    "kill_deficit": "Kill deficit (per kill)",
    "tower_deficit": "Tower deficit (per tower)",
    "dragon_deficit": "Dragon deficit (per dragon)",
    "grub_deficit": "Void grub deficit (per grub)",
    "max_player_deaths": "Most deaths by one player (per death)",
    "tier_diamond_master": "Diamond–Master (vs Iron–Emerald)",
    "tier_gm_challenger": "GM–Challenger (vs Iron–Emerald)",
}


def behind_team_snapshots(fact_match: pd.DataFrame, fact_team_minute: pd.DataFrame,
                          minute: int = SNAPSHOT_MINUTE) -> pd.DataFrame:
    """One row per eligible game: the team behind in gold at `minute`, with deficits vs enemy."""
    games = fact_match[~fact_match.is_remake & ~fact_match.surrender_before_15
                       & (fact_match.game_duration_s >= 15 * 60)]
    cols = ["total_gold", "kills", "towers_destroyed", "dragons", "grubs", "max_player_deaths"]
    now = fact_team_minute[fact_team_minute.minute == minute].set_index(["match_id", "team_id"])
    before = fact_team_minute[fact_team_minute.minute == 10].set_index(["match_id", "team_id"])

    rows = []
    for g in games.itertuples(index=False):
        try:
            blue, red = now.loc[(g.match_id, 100), cols], now.loc[(g.match_id, 200), cols]
            blue10 = before.loc[(g.match_id, 100), "total_gold"]
            red10 = before.loc[(g.match_id, 200), "total_gold"]
        except KeyError:
            continue
        behind_id, own, enemy = (100, blue, red) if blue.total_gold < red.total_gold \
            else (200, red, blue)
        own10, enemy10 = (blue10, red10) if behind_id == 100 else (red10, blue10)
        deficit = enemy.total_gold - own.total_gold
        rows.append({
            "match_id": g.match_id,
            "tier_group": g.tier_group,
            "patch": g.patch,
            "team_id": behind_id,
            "gold_deficit": deficit,
            "gold_trend": deficit - (enemy10 - own10),
            "kill_deficit": enemy.kills - own.kills,
            "tower_deficit": enemy.towers_destroyed - own.towers_destroyed,
            "dragon_deficit": enemy.dragons - own.dragons,
            "grub_deficit": enemy.grubs - own.grubs,
            "max_player_deaths": own.max_player_deaths,
            "early_surrender": bool(g.ended_in_early_surrender
                                    and g.surrendering_team_id == behind_id),
            "won": g.winning_team_id == behind_id,
        })
    return pd.DataFrame(rows)


def surrender_curve(snap: pd.DataFrame, bins=DEFICIT_BINS) -> pd.DataFrame:
    """Early-surrender rate of the team behind, by gold deficit at 14:00, per tier group."""
    labels = [f"{int(lo / 1000)}k+" if hi == float("inf") else f"{int(lo / 1000)}–{int(hi / 1000)}k"
              for lo, hi in zip(bins[:-1], bins[1:], strict=True)]
    df = snap.assign(deficit_bin=pd.cut(snap.gold_deficit, bins, right=False, labels=labels))
    rows = []
    for (group, bin_), g in df.groupby(["tier_group", "deficit_bin"], observed=True):
        k = int(g.early_surrender.sum())
        lo, hi = wilson_interval(k, len(g))
        rows.append({"tier_group": group, "deficit_bin": bin_, "teams": len(g), "surrenders": k,
                     "rate": k / len(g), "ci_low": lo, "ci_high": hi,
                     "win_rate_if_played_on": g.loc[~g.early_surrender, "won"].mean()})
    out = pd.DataFrame(rows)
    out["deficit_bin"] = pd.Categorical(out.deficit_bin, categories=labels, ordered=True)
    out["tier_group"] = pd.Categorical(out.tier_group, categories=GROUP_ORDER, ordered=True)
    return out.sort_values(["tier_group", "deficit_bin"]).reset_index(drop=True)


def model_frame(snap: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    X = pd.DataFrame({
        "gold_deficit_k": snap.gold_deficit / 1000,
        "gold_trend_k": snap.gold_trend / 1000,
        "kill_deficit": snap.kill_deficit,
        "tower_deficit": snap.tower_deficit,
        "dragon_deficit": snap.dragon_deficit,
        "grub_deficit": snap.grub_deficit,
        "max_player_deaths": snap.max_player_deaths,
        "tier_diamond_master": (snap.tier_group == "diamond_master").astype(float),
        "tier_gm_challenger": (snap.tier_group == "gm_challenger").astype(float),
    })
    return X, snap.early_surrender.astype(float)


def enough_events(snap: pd.DataFrame, terms: int) -> bool:
    """Can a model with this many terms be estimated?

    Needs EVENTS_PER_TERM surrenders (and non-surrenders) per term, and both outcomes in every
    tier group: with no surrender at all in a group, its odds ratio would be zero or infinite.
    """
    y = snap.early_surrender
    if min(y.sum(), (~y).sum()) < EVENTS_PER_TERM * terms:
        return False
    return bool((snap.groupby("tier_group").early_surrender.nunique().reindex(GROUP_ORDER) == 2
                 ).all())


def fit_models(snap: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Gold + tier only, and the full model. Odds ratios with 95% Wald intervals.

    A model the sample is too small for is left out of the result.
    """
    X, y = model_frame(snap)
    terms = {"model_gold_tier": BASE_TERMS, "model_full": list(X.columns)}
    return {name: fit_logit(X[cols], y) for name, cols in terms.items()
            if enough_events(snap, len(cols))}


def summary_markdown(snap: pd.DataFrame, curve: pd.DataFrame,
                     models: dict[str, pd.DataFrame]) -> str:
    def pct(x):
        return f"{x * 100:.1f}%"

    lines = [
        "# Analysis 2: what goes with an early surrender?",
        "",
        f"Unit: the team behind in gold at {SNAPSHOT_MINUTE}:00, one per game "
        f"({len(snap):,} games that reached 15:00; remakes and pre-15:00 surrenders excluded). "
        "Outcome: that team surrendered between 15:00 and 20:00. All features are measured "
        f"at {SNAPSHOT_MINUTE}:00.",
        "",
        "## Early-surrender rate by tier group",
        "",
        "| Tier group | Teams behind | Early surrenders | Rate |",
        "|---|---|---|---|",
    ]
    for group in GROUP_ORDER:
        g = snap[snap.tier_group == group]
        k = int(g.early_surrender.sum())
        lo, hi = wilson_interval(k, len(g))
        lines.append(f"| {GROUP_LABELS[group]} | {len(g):,} | {k} | {pct(k / len(g))} "
                     f"({pct(lo)}–{pct(hi)}) |")
    lines += ["", f"## Early-surrender rate by gold deficit at {SNAPSHOT_MINUTE}:00", "",
              "| Deficit | " + " | ".join(GROUP_LABELS[g] for g in GROUP_ORDER) + " |",
              "|---|---|---|---|"]
    for bin_ in curve.deficit_bin.cat.categories:
        cells = []
        for group in GROUP_ORDER:
            r = curve[(curve.tier_group == group) & (curve.deficit_bin == bin_)]
            if not len(r):
                cells.append("–")
                continue
            r = r.iloc[0]
            cells.append(f"{pct(r.rate)} ({int(r.surrenders)}/{int(r.teams)})")
        lines.append(f"| {bin_} | " + " | ".join(cells) + " |")
    for name, title in (("model_gold_tier", "Model 1: gold deficit + tier group"),
                        ("model_full", "Model 2: all features")):
        lines += ["", f"## {title} (logistic regression, odds ratios)", ""]
        if name not in models:
            lines.append(f"Not estimated: {int(snap.early_surrender.sum())} early surrenders are "
                         "too few, or one tier group has none.")
            continue
        lines += [
                  "| Term | Odds ratio | 95% interval | z |", "|---|---|---|---|"]
        for r in models[name].itertuples():
            if r.term == "intercept":
                continue
            lines.append(f"| {FEATURES.get(r.term, r.term)} | {r.odds_ratio:.2f} | "
                         f"{r.or_low:.2f}–{r.or_high:.2f} | {r.z:.1f} |")
    return "\n".join(lines) + "\n"
