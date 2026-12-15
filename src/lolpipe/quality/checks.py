"""Data-quality checks on the processed tables.

    lolpipe-quality     # reads data/processed/*.parquet, writes quality_report.json

Each check returns how many rows/matches fail and a few example match IDs. The command exits
with status 1 if any check fails, so it can gate a scheduled pipeline run.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from lolpipe.config import RANKED_SOLO_QUEUE_ID, add_server_argument, load_settings
from lolpipe.transform.parse import TEAM_OBJECTIVES

Tables = dict[str, pd.DataFrame]
COUNTERS_FROM_RIOT = [c for c in TEAM_OBJECTIVES.values() if c != "kills"]
# Riot's team kill totals leave out deaths to neutral monsters. The timeline marks the killing
# source, but a few deaths with mixed monster + champion damage stay ambiguous, so kills get a
# small tolerance: at most 1% of matches off, and never by more than 2 kills per team.
KILLS_MAX_MISMATCH_SHARE = 0.01
KILLS_MAX_DIFF = 2
MONOTONIC_COUNTERS = ["kills", "deaths", "towers_destroyed", "inhibitors_destroyed",
                      "plates_destroyed", "dragons", "heralds", "grubs", "barons",
                      "max_player_deaths", "total_gold", "total_xp", "cs"]
DURATION_TOLERANCE_S = 5


@dataclass
class CheckResult:
    name: str
    category: str  # uniqueness | completeness | accuracy | validity | consistency
    description: str
    failing: int
    examples: list[str] = field(default_factory=list)
    allowed: int = 0  # failures tolerated before the check fails (documented per check)

    @property
    def passed(self) -> bool:
        return self.failing <= self.allowed


def _result(name, category, description, bad_ids, allowed=0) -> CheckResult:
    ids = sorted(set(map(str, bad_ids)))
    return CheckResult(name, category, description, len(ids), ids[:5], allowed)


# -- uniqueness -------------------------------------------------------------------------------
def unique_matches(t: Tables) -> CheckResult:
    fm = t["fact_match"]
    return _result("unique_match_id", "uniqueness", "fact_match has one row per match_id",
                   fm.loc[fm.match_id.duplicated(), "match_id"])


def unique_team_minute_keys(t: Tables) -> CheckResult:
    ftm = t["fact_team_minute"]
    dup = ftm.duplicated(["match_id", "team_id", "frame_index"], keep=False)
    regular = ftm[~ftm.is_final_frame]
    dup_minute = regular.duplicated(["match_id", "team_id", "minute"], keep=False)
    bad = pd.concat([ftm.loc[dup, "match_id"], regular.loc[dup_minute, "match_id"]])
    return _result("unique_team_minute", "uniqueness",
                   "one fact_team_minute row per (match, team, frame) and per regular minute", bad)


# -- completeness -----------------------------------------------------------------------------
def tables_cover_same_matches(t: Tables) -> CheckResult:
    ids = set(t["fact_match"].match_id)
    bad = set()
    for name in ("fact_team", "fact_participant", "fact_team_minute"):
        other = set(t[name].match_id)
        bad |= (ids ^ other)
    return _result("tables_cover_same_matches", "completeness",
                   "every match appears in all four tables (and nothing extra)", bad)


def ten_players_two_teams(t: Tables) -> CheckResult:
    fp = t["fact_participant"]
    per_team = fp.groupby(["match_id", "team_id"]).size().unstack(fill_value=0)
    bad_team = per_team.index[(per_team != 5).any(axis=1) | (per_team.shape[1] != 2)]
    dup = fp.loc[fp.duplicated(["match_id", "participant_id"]), "match_id"]
    ft = t["fact_team"]
    bad_ft = ft.groupby("match_id").team_id.nunique().loc[lambda s: s != 2].index
    return _result("ten_players_two_teams", "completeness",
                   "each match has 2 teams with 5 unique players each",
                   list(bad_team) + list(dup) + list(bad_ft))


def timeline_has_no_gaps(t: Tables) -> CheckResult:
    regular = t["fact_team_minute"].loc[lambda d: ~d.is_final_frame]
    g = regular.groupby(["match_id", "team_id"]).minute.agg(["min", "max", "count"])
    bad = g.index[(g["min"] != 0) | (g["max"] - g["min"] + 1 != g["count"])]
    return _result("timeline_no_gaps", "completeness",
                   "regular frames cover every minute from 0 with no gaps",
                   [m for m, _ in bad])


def timeline_reaches_game_end(t: Tables) -> CheckResult:
    ftm, fm = t["fact_team_minute"], t["fact_match"]
    final = ftm[ftm.is_final_frame].drop_duplicates("match_id")[["match_id", "timestamp_ms"]]
    merged = fm[["match_id", "game_duration_s"]].merge(final, how="left")
    off = (merged.timestamp_ms / 1000 - merged.game_duration_s).abs()
    bad = merged.loc[off.isna() | (off > DURATION_TOLERANCE_S), "match_id"]
    return _result("timeline_reaches_game_end", "completeness",
                   f"last timeline frame is within {DURATION_TOLERANCE_S}s of the game length", bad)


# -- accuracy ---------------------------------------------------------------------------------
def final_frame_matches_riot_totals(t: Tables) -> CheckResult:
    ftm, ft = t["fact_team_minute"], t["fact_team"]
    final = ftm[ftm.is_final_frame][["match_id", "team_id", *COUNTERS_FROM_RIOT]]
    merged = ft[["match_id", "team_id", *COUNTERS_FROM_RIOT]].merge(
        final, on=["match_id", "team_id"], suffixes=("_riot", "_timeline"))
    mismatch = pd.Series(False, index=merged.index)
    for col in COUNTERS_FROM_RIOT:
        mismatch |= merged[f"{col}_riot"] != merged[f"{col}_timeline"]
    return _result("final_frame_matches_riot", "accuracy",
                   "end-of-game structures and epic monsters rebuilt from timeline events equal "
                   "Riot's team totals (towers, inhibitors, dragons, heralds, grubs, barons)",
                   merged.loc[mismatch, "match_id"])


def kills_match_riot(t: Tables) -> CheckResult:
    ftm, ft = t["fact_team_minute"], t["fact_team"]
    final = ftm[ftm.is_final_frame][["match_id", "team_id", "kills"]]
    merged = ft[["match_id", "team_id", "kills"]].merge(
        final, on=["match_id", "team_id"], suffixes=("_riot", "_timeline"))
    diff = (merged.kills_riot - merged.kills_timeline).abs()
    matches = t["fact_match"].match_id.nunique()
    allowed = 0 if (diff > KILLS_MAX_DIFF).any() else int(matches * KILLS_MAX_MISMATCH_SHARE)
    return _result("kills_match_riot", "accuracy",
                   f"end-of-game kills equal Riot's team totals (tolerance: "
                   f"{KILLS_MAX_MISMATCH_SHARE:.0%} of matches, at most {KILLS_MAX_DIFF} per team)",
                   merged.loc[diff > 0, "match_id"], allowed)


def counters_never_decrease(t: Tables) -> CheckResult:
    ftm = t["fact_team_minute"].sort_values(["match_id", "team_id", "frame_index"])
    diffs = ftm.groupby(["match_id", "team_id"])[MONOTONIC_COUNTERS].diff()
    bad = ftm.loc[(diffs < 0).any(axis=1), "match_id"]
    return _result("counters_never_decrease", "accuracy",
                   "cumulative counters (kills, structures, gold, XP, ...) never go down", bad)


# -- validity / consistency -------------------------------------------------------------------
def valid_match_fields(t: Tables) -> CheckResult:
    fm = t["fact_match"]
    bad = (
        (fm.queue_id != RANKED_SOLO_QUEUE_ID)
        | (fm.game_duration_s <= 0)
        | fm.patch.isna()
        | fm.game_start_ms.isna()
        | (~fm.is_remake & ~fm.winning_team_id.isin([100, 200]))
    )
    return _result("valid_match_fields", "validity",
                   "ranked solo queue, positive duration, known patch/start time, valid winner",
                   fm.loc[bad, "match_id"])


def wins_agree(t: Tables) -> CheckResult:
    fm, ft, fp = t["fact_match"], t["fact_team"], t["fact_participant"]
    played = fm.loc[~fm.is_remake, ["match_id", "winning_team_id"]]
    team = ft.merge(played, on="match_id")
    bad_team = team.loc[team.win != (team.team_id == team.winning_team_id), "match_id"]
    players = fp.merge(played, on="match_id")
    bad_players = players.loc[players.win != (players.team_id == players.winning_team_id),
                              "match_id"]
    return _result("wins_agree", "consistency",
                   "fact_match winner, fact_team.win and every player's win agree",
                   pd.concat([bad_team, bad_players]))


def surrender_labels_consistent(t: Tables) -> CheckResult:
    fm = t["fact_match"]
    early, pre15, surr = fm.ended_in_early_surrender, fm.surrender_before_15, fm.ended_in_surrender
    bad = (
        ((early | pre15) & ~surr)
        | (early & pre15)
        | (fm.is_remake & surr)
        | (surr & (fm.surrendering_team_id == fm.winning_team_id))
    )
    return _result("surrender_labels_consistent", "consistency",
                   "early / before-15 surrenders are surrenders, never both, never remakes, "
                   "and the surrendering team lost", fm.loc[bad, "match_id"])


CHECKS: list[Callable[[Tables], CheckResult]] = [
    unique_matches, unique_team_minute_keys,
    tables_cover_same_matches, ten_players_two_teams, timeline_has_no_gaps,
    timeline_reaches_game_end,
    final_frame_matches_riot_totals, kills_match_riot, counters_never_decrease,
    valid_match_fields, wins_agree, surrender_labels_consistent,
]


def run_checks(tables: Tables) -> list[CheckResult]:
    return [check(tables) for check in CHECKS]


def summary(tables: Tables) -> dict:
    """Context for the report: size, coverage by group and patch, date range."""
    fm = tables["fact_match"]
    start = pd.to_datetime(fm.game_start_ms, unit="ms", utc=True)
    return {
        "matches": int(len(fm)),
        "by_tier_group": {k: int(v) for k, v in fm.tier_group.value_counts().sort_index().items()},
        "by_patch": {k: int(v) for k, v in fm.patch.value_counts().sort_index().items()},
        "remakes": int(fm.is_remake.sum()),
        "first_game_utc": start.min().isoformat() if len(fm) else None,
        "last_game_utc": start.max().isoformat() if len(fm) else None,
    }


def load_tables(folder: Path) -> Tables:
    names = ("fact_match", "fact_team", "fact_participant", "fact_team_minute")
    missing = [n for n in names if not (folder / f"{n}.parquet").exists()]
    if missing:
        raise FileNotFoundError(f"missing {', '.join(missing)} in {folder}; run lolpipe-transform")
    return {n: pd.read_parquet(folder / f"{n}.parquet") for n in names}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lolpipe-quality", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, default=None,
                        help="processed tables folder (default: DATA_DIR/processed)")
    add_server_argument(parser)
    args = parser.parse_args(argv)
    folder = args.dir or load_settings(require_api_key=False,
                                       server=args.server).data_dir / "processed"
    try:
        tables = load_tables(folder)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    results = run_checks(tables)
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        extra = ""
        if r.failing:
            extra = f"  {r.failing} failing (allowed {r.allowed}), e.g. {', '.join(r.examples)}"
        print(f"[{status}] {r.category:<12} {r.name}{extra}")

    report = {
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "summary": summary(tables),
        "passed": all(r.passed for r in results),
        "checks": [{**asdict(r), "passed": r.passed} for r in results],
    }
    out = folder / "quality_report.json"
    out.write_text(json.dumps(report, indent=2))
    print(f"\n{sum(r.passed for r in results)}/{len(results)} checks passed. Report: {out}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
