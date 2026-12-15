"""Static charts for the README (matplotlib, imported lazily so tests don't need it).

Colors: the first three slots of the validated categorical palette, in fixed order
(blue, orange, aqua). Orange and aqua are below 3:1 contrast on white, so every series also
has a distinct marker and a direct label, and summary.md carries the numbers as a table.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from lolpipe.analysis.stomps import GROUP_LABELS, GROUP_ORDER

COLORS = {"iron_emerald": "#257de0", "diamond_master": "#f47230", "gm_challenger": "#00b894"}
MARKERS = {"iron_emerald": "o", "diamond_master": "s", "gm_challenger": "^"}
TEXT = "#1f1f1f"
TEXT_SECONDARY = "#6b6b6b"
GRID = "#e6e6e6"


def _style(ax, title: str, subtitle: str) -> None:
    ax.set_title(title, loc="left", fontsize=13, color=TEXT, pad=22, fontweight="bold")
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=9.5, color=TEXT_SECONDARY)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def leader_win_chart(curve: pd.DataFrame, path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 4.6), dpi=150)
    bins = list(curve.lead_bin.cat.categories)
    x = range(len(bins))
    for group in GROUP_ORDER:
        g = curve[curve.tier_group == group].set_index("lead_bin").reindex(bins)
        color = COLORS[group]
        ax.fill_between(x, g.ci_low * 100, g.ci_high * 100, color=color, alpha=0.10, lw=0)
        ax.plot(x, g.win_rate * 100, color=color, lw=2, marker=MARKERS[group], ms=6,
                markeredgecolor="white", markeredgewidth=1.5, label=GROUP_LABELS[group])
    ax.set_xticks(list(x), bins)
    ax.set_xlabel("Gold lead at 15:00", color=TEXT_SECONDARY, fontsize=9.5)
    ax.set_ylabel("Leading team's win rate (%)", color=TEXT_SECONDARY, fontsize=9.5)
    ax.set_ylim(45, 102)
    ax.axhline(50, color="#9c9c9c", lw=1, ls=(0, (3, 3)))
    ax.text(len(bins) - 0.6, 51, "coin flip", fontsize=8.5, color=TEXT_SECONDARY, ha="right")
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    _style(ax, "A 5k gold lead at 15 minutes wins about 9 games in 10",
           "Win rate of the team ahead at 15:00 by size of lead, with 95% intervals. "
           "Same pattern in every tier group.")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def stomp_rate_chart(rates: pd.DataFrame, path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 4.4), dpi=150)
    thresholds = sorted(rates.threshold.unique())
    width = 0.26
    for i, group in enumerate(GROUP_ORDER):
        g = rates[rates.tier_group == group].set_index("threshold").reindex(thresholds)
        xs = [t_i + (i - 1) * (width + 0.02) for t_i in range(len(thresholds))]
        ax.bar(xs, g.rate * 100, width=width, color=COLORS[group], label=GROUP_LABELS[group],
               edgecolor="white", linewidth=2)
        ax.errorbar(xs, g.rate * 100,
                    yerr=[(g.rate - g.ci_low) * 100, (g.ci_high - g.rate) * 100],
                    fmt="none", ecolor="#4a4a4a", elinewidth=1, capsize=3)
        mid = thresholds.index(5000)
        ax.text(xs[mid], g.ci_high.iloc[mid] * 100 + 1, f"{g.rate.iloc[mid] * 100:.0f}%",
                ha="center", fontsize=9, color=TEXT)
    ax.set_xticks(range(len(thresholds)), [f"≥ {t // 1000}k gold" for t in thresholds])
    ax.set_ylabel("Share of games (%)", color=TEXT_SECONDARY, fontsize=9.5)
    ax.legend(frameon=False, fontsize=9)
    _style(ax, "About 1 in 5 games is already one-sided at 15 minutes",
           "Share of games where one team leads by at least the threshold at 15:00, "
           "with 95% intervals.")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def surrender_curve_chart(curve: pd.DataFrame, path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 4.6), dpi=150)
    bins = list(curve.deficit_bin.cat.categories)
    x = range(len(bins))
    for group in GROUP_ORDER:
        g = curve[curve.tier_group == group].set_index("deficit_bin").reindex(bins)
        color = COLORS[group]
        ax.fill_between(x, g.ci_low * 100, g.ci_high * 100, color=color, alpha=0.10, lw=0)
        ax.plot(x, g.rate * 100, color=color, lw=2, marker=MARKERS[group], ms=6,
                markeredgecolor="white", markeredgewidth=1.5, label=GROUP_LABELS[group])
    ax.set_xticks(list(x), bins)
    ax.set_xlabel("Gold deficit at 14:00", color=TEXT_SECONDARY, fontsize=9.5)
    ax.set_ylabel("Surrendered at 15:00–20:00 (%)", color=TEXT_SECONDARY, fontsize=9.5)
    ax.set_ylim(0, 70)
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    _style(ax, "Top players give up sooner at the same deficit",
           "Early-surrender rate of the team behind at 14:00, by gold deficit, "
           "with 95% intervals.")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def odds_ratio_chart(model: pd.DataFrame, labels: dict[str, str], path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    terms = model[model.term != "intercept"].iloc[::-1].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(8, 4.8), dpi=150)
    ys = range(len(terms))
    for y, r in zip(ys, terms.itertuples(), strict=True):
        clear = r.or_low > 1 or r.or_high < 1
        color = "#257de0" if clear else "#9c9c9c"
        ax.plot([r.or_low, r.or_high], [y, y], color=color, lw=2, solid_capstyle="round")
        ax.plot(r.odds_ratio, y, "o", color=color, ms=8, markeredgecolor="white",
                markeredgewidth=1.5)
        ax.text(r.or_high * 1.04, y, f"{r.odds_ratio:.2f}", va="center", fontsize=8.5,
                color=TEXT)
    ax.axvline(1, color="#6b6b6b", lw=1, ls=(0, (3, 3)))
    ax.set_xscale("log")
    ax.minorticks_off()
    ticks = [0.5, 0.75, 1, 1.5, 2, 3]
    ax.set_xticks(ticks, [f"{t:g}×" for t in ticks])
    ax.set_xlim(0.5, 3)
    ax.set_yticks(list(ys), [labels.get(t, t) for t in terms.term])
    ax.set_xlabel("Odds ratio for surrendering early (log scale; 1× = no effect)",
                  color=TEXT_SECONDARY, fontsize=9.5)
    _style(ax, "What goes with an early surrender, all else equal",
           "Team behind at 14:00. Blue: 95% interval excludes 1×. Not causal.")
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.yaxis.grid(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def region_rates_chart(rates: pd.DataFrame, servers: list[str], title: str, subtitle: str,
                       ylabel: str, path: Path) -> Path:
    """Grouped bars: one group per server, one bar per tier group, with 95% intervals."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from lolpipe.analysis.regions import SERVER_LABELS

    fig, ax = plt.subplots(figsize=(8, 4.4), dpi=150)
    width = 0.26
    for i, group in enumerate(GROUP_ORDER):
        g = rates[rates.tier_group == group].set_index("server").reindex(servers)
        xs = [s_i + (i - 1) * (width + 0.02) for s_i in range(len(servers))]
        ax.bar(xs, g.rate * 100, width=width, color=COLORS[group], label=GROUP_LABELS[group],
               edgecolor="white", linewidth=2)
        ax.errorbar(xs, g.rate * 100, yerr=[(g.rate - g.ci_low) * 100,
                                            (g.ci_high - g.rate) * 100],
                    fmt="none", ecolor="#4a4a4a", elinewidth=1, capsize=3)
    ax.set_xticks(range(len(servers)), [SERVER_LABELS.get(s, s) for s in servers])
    ax.set_ylabel(ylabel, color=TEXT_SECONDARY, fontsize=9.5)
    ax.legend(frameon=False, fontsize=9, ncol=3, loc="upper center",
              bbox_to_anchor=(0.5, -0.1))
    _style(ax, title, subtitle)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def region_odds_chart(odds: pd.DataFrame, servers: list[str], path: Path) -> Path:
    """GM–Challenger vs Iron–Emerald odds ratio per server, with 95% intervals."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from lolpipe.analysis.regions import SERVER_LABELS

    gm = odds[odds.term == "tier_gm_challenger"].set_index("server").reindex(servers)
    fig, ax = plt.subplots(figsize=(8, 3.2), dpi=150)
    ys = list(range(len(servers)))[::-1]
    for y, server in zip(ys, servers, strict=True):
        r = gm.loc[server]
        clear = r.or_low > 1 or r.or_high < 1
        color = COLORS["gm_challenger"] if clear else "#9c9c9c"
        ax.plot([r.or_low, r.or_high], [y, y], color=color, lw=2, solid_capstyle="round")
        ax.plot(r.odds_ratio, y, MARKERS["gm_challenger"], color=color, ms=9,
                markeredgecolor="white", markeredgewidth=1.5)
        ax.text(r.or_high * 1.04, y, f"{r.odds_ratio:.2f}×", va="center", fontsize=9,
                color=TEXT)
    ax.axvline(1, color="#6b6b6b", lw=1, ls=(0, (3, 3)))
    ax.set_xscale("log")
    ax.minorticks_off()
    ticks = [0.5, 0.75, 1, 1.5, 2, 3]
    ax.set_xticks(ticks, [f"{t:g}×" for t in ticks])
    ax.set_xlim(0.5, 3.5)
    ax.set_yticks(ys, [SERVER_LABELS.get(s, s) for s in servers])
    ax.set_xlabel("Odds ratio, GM–Challenger vs Iron–Emerald, same gold deficit (log scale)",
                  color=TEXT_SECONDARY, fontsize=9.5)
    _style(ax, "Do top players give up sooner on every server?",
           "Early surrender of the team behind at 14:00. Colored: 95% interval excludes 1×.")
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.yaxis.grid(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path
