"""Compare the two analyses across Riot servers (NA, KR, EUW).

    lolpipe-analyze regions --servers na kr euw     # writes results/regions/

Each server's tables are read from its own folder (DATA_DIR for NA, DATA_DIR/<server> for the
others). Same definitions as analyses 1 and 2, run per server, then put side by side.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from lolpipe.analysis.logit import fit_logit
from lolpipe.analysis.stats import wilson_interval
from lolpipe.analysis.stomps import GROUP_LABELS, GROUP_ORDER, leads_at
from lolpipe.analysis.surrender import behind_team_snapshots, model_frame

SERVER_LABELS = {"na": "NA", "kr": "KR", "euw": "EUW"}


def load_server(processed: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    return (pd.read_parquet(processed / "fact_match.parquet"),
            pd.read_parquet(processed / "fact_team_minute.parquet"))


def compare(per_server: dict[str, tuple[pd.DataFrame, pd.DataFrame]],
            threshold: int = 5000) -> dict[str, pd.DataFrame]:
    stomp_rows, surrender_rows, model_rows = [], [], []
    for server, (fm, ftm) in per_server.items():
        leads = leads_at(fm, ftm)
        snap = behind_team_snapshots(fm, ftm)
        for group in GROUP_ORDER:
            g = leads[leads.tier_group == group]
            k = int((g.abs_lead >= threshold).sum())
            lo, hi = wilson_interval(k, len(g))
            stomp_rows.append({"server": server, "tier_group": group, "games": len(g),
                               "stomps": k, "rate": k / len(g) if len(g) else float("nan"),
                               "ci_low": lo, "ci_high": hi,
                               "leader_win_rate": g.loc[g.abs_lead >= threshold,
                                                        "leader_won"].mean()})
            s = snap[snap.tier_group == group]
            k = int(s.early_surrender.sum())
            lo, hi = wilson_interval(k, len(s))
            surrender_rows.append({"server": server, "tier_group": group, "teams": len(s),
                                   "early_surrenders": k,
                                   "rate": k / len(s) if len(s) else float("nan"),
                                   "ci_low": lo, "ci_high": hi})
        X, y = model_frame(snap)
        fit = fit_logit(X[["gold_deficit_k", "tier_diamond_master", "tier_gm_challenger"]], y)
        for r in fit[fit.term != "intercept"].itertuples():
            model_rows.append({"server": server, "term": r.term, "odds_ratio": r.odds_ratio,
                               "or_low": r.or_low, "or_high": r.or_high, "z": r.z})
    return {"stomp_rates": pd.DataFrame(stomp_rows),
            "surrender_rates": pd.DataFrame(surrender_rows),
            "tier_odds_ratios": pd.DataFrame(model_rows)}


def summary_markdown(results: dict[str, pd.DataFrame], servers: list[str]) -> str:
    def pct(x):
        return f"{x * 100:.1f}%"

    def table(df, value_col, title):
        head = "| Tier group | " + " | ".join(SERVER_LABELS.get(s, s) for s in servers) + " |"
        lines = [f"## {title}", "", head, "|---" * (len(servers) + 1) + "|"]
        for group in GROUP_ORDER:
            cells = []
            for server in servers:
                r = df[(df.server == server) & (df.tier_group == group)].iloc[0]
                cells.append(f"{pct(r[value_col])} ({pct(r.ci_low)}–{pct(r.ci_high)})")
            lines.append(f"| {GROUP_LABELS[group]} | " + " | ".join(cells) + " |")
        return lines

    lines = ["# Region comparison", "",
             "Same definitions as analyses 1 and 2, run separately per server. "
             "Intervals are 95% (Wilson for rates, Wald for odds ratios).", ""]
    lines += table(results["stomp_rates"], "rate", "Share of games with a 5k+ lead at 15:00")
    lines += [""] + table(results["surrender_rates"], "rate",
                          "Early-surrender rate of the team behind at 14:00")
    lines += ["", "## Odds of an early surrender vs Iron–Emerald, at the same gold deficit", "",
              "| Server | Diamond–Master | GM–Challenger |", "|---|---|---|"]
    m = results["tier_odds_ratios"]
    for server in servers:
        cells = []
        for term in ("tier_diamond_master", "tier_gm_challenger"):
            r = m[(m.server == server) & (m.term == term)].iloc[0]
            cells.append(f"{r.odds_ratio:.2f}× ({r.or_low:.2f}–{r.or_high:.2f})")
        lines.append(f"| {SERVER_LABELS.get(server, server)} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
