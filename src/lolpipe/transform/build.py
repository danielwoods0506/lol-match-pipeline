"""Build Parquet tables from the raw downloads.

    lolpipe-transform    # writes data/processed/<table>.parquet for each fact table

Reads the collector's state DB for the list of downloaded matches and their tier group, so
only completed downloads are processed. Rebuilds the tables from scratch each run.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

import pandas as pd

from lolpipe.config import add_server_argument, load_settings
from lolpipe.ingest.storage import RawStore
from lolpipe.transform.parse import has_result, parse_match, parse_teams, parse_timeline

log = logging.getLogger("lolpipe")

TABLES = ("fact_match", "fact_team", "fact_participant", "fact_team_minute")


def downloaded_matches(state_db: Path) -> list[sqlite3.Row]:
    conn = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(
            "SELECT match_id, tier_group, seed_tier FROM matches WHERE status = 'done' "
            "ORDER BY match_id"
        ).fetchall()
    finally:
        conn.close()


def build_tables(raw: RawStore, matches: list) -> dict[str, pd.DataFrame]:
    match_rows, team_rows, participant_rows, minute_rows = [], [], [], []
    skipped, no_result = 0, []
    for n, m in enumerate(matches, 1):
        match_id = m["match_id"]
        if not (raw.exists("matches", match_id) and raw.exists("timelines", match_id)):
            skipped += 1
            continue
        match = raw.load("matches", match_id)
        if not has_result(match):
            no_result.append(match_id)
            continue
        match_row, participants = parse_match(match, m["tier_group"], m["seed_tier"])
        team_of = {p["participant_id"]: p["team_id"] for p in participants}
        match_rows.append(match_row)
        team_rows.extend(parse_teams(match))
        participant_rows.extend(participants)
        minute_rows.extend(parse_timeline(raw.load("timelines", match_id), team_of))
        if n % 500 == 0:
            log.info("parsed %d / %d matches", n, len(matches))
    if skipped:
        log.warning("skipped %d matches with missing raw files", skipped)
    if no_result:
        log.warning("left out %d matches that were stopped without a winner: %s",
                    len(no_result), ", ".join(no_result[:5]))
    team_minute = pd.DataFrame(minute_rows)
    if not team_minute.empty:
        team_minute["minute"] = team_minute["minute"].astype("Int64")  # null on final frame
    return {
        "fact_match": pd.DataFrame(match_rows),
        "fact_team": pd.DataFrame(team_rows),
        "fact_participant": pd.DataFrame(participant_rows),
        "fact_team_minute": team_minute,
    }


def write_tables(tables: dict[str, pd.DataFrame], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        path = out_dir / f"{name}.parquet"
        tmp = path.with_name(path.name + ".tmp")
        df.to_parquet(tmp, index=False)
        tmp.replace(path)
        log.info("wrote %s: %d rows", path, len(df))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lolpipe-transform", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=None,
                        help="output folder (default: DATA_DIR/processed)")
    add_server_argument(parser)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = load_settings(require_api_key=False, server=args.server)
    state_db = settings.data_dir / "collector.sqlite"
    if not state_db.exists():
        print(f"error: {state_db} not found; run lolpipe-collect first", file=sys.stderr)
        return 2
    matches = downloaded_matches(state_db)
    log.info("transforming %d downloaded matches", len(matches))
    tables = build_tables(RawStore(settings.data_dir), matches)
    write_tables(tables, args.out or settings.data_dir / "processed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
