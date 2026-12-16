"""Load data/processed/*.parquet into the Postgres warehouse (schema `lol`).

    lolpipe-load      # uses DATABASE_URL from .env

Idempotent: each table is copied into a temporary staging table with COPY and then upserted
(INSERT ... ON CONFLICT DO UPDATE), so re-running after a new collection only adds or refreshes
rows. Tables load parent-first so foreign keys hold. Each run is recorded in lol.load_run.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from importlib import resources
from pathlib import Path

import pandas as pd
import psycopg

from lolpipe.config import add_server_argument, load_settings
from lolpipe.quality.checks import load_tables

log = logging.getLogger("lolpipe")

TIER_GROUPS = [("iron_emerald", "Iron–Emerald", 1), ("diamond_master", "Diamond–Master", 2),
               ("gm_challenger", "Grandmaster–Challenger", 3)]
# (table, primary key) in load order: parents before children
TABLES = [
    ("fact_match", ["match_id"]),
    ("fact_team", ["match_id", "team_id"]),
    ("fact_participant", ["match_id", "participant_id"]),
    ("fact_team_minute", ["match_id", "team_id", "frame_index"]),
]


def read_sql(name: str) -> str:
    return resources.files("lolpipe.load").joinpath("sql", name).read_text(encoding="utf-8")


def prepare(tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Shape the Parquet tables for the warehouse columns."""
    out = {name: df.copy() for name, df in tables.items()}
    fm = out["fact_match"]
    if "platform" not in fm:
        fm["platform"] = fm.match_id.str.split("_").str[0].str.lower()
    fm["game_start"] = pd.to_datetime(fm.pop("game_start_ms"), unit="ms", utc=True)
    for column in ("winning_team_id", "surrendering_team_id"):
        fm[column] = fm[column].astype("Int64")  # one missing value makes pandas use 200.0
    return out


def patch_rows(fact_match: pd.DataFrame) -> pd.DataFrame:
    return (fact_match.groupby("patch").game_start.agg(["min", "max"])
            .rename(columns={"min": "first_game_at", "max": "last_game_at"}).reset_index())


def _rows(df: pd.DataFrame, columns: list[str]):
    """Yield plain Python tuples with None for missing values (COPY-friendly)."""
    frame = df[columns].astype(object).where(df[columns].notna(), None)
    yield from frame.itertuples(index=False, name=None)


def upsert(cur: psycopg.Cursor, table: str, key: list[str], df: pd.DataFrame,
           columns: list[str]) -> int:
    stage = f"stage_{table}"
    cur.execute(f"CREATE TEMP TABLE {stage} (LIKE lol.{table} INCLUDING DEFAULTS) ON COMMIT DROP")
    col_list = ", ".join(columns)
    with cur.copy(f"COPY {stage} ({col_list}) FROM STDIN") as copy:
        for row in _rows(df, columns):
            copy.write_row(row)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c not in key)
    conflict = f"DO UPDATE SET {updates}" if updates else "DO NOTHING"
    cur.execute(f"INSERT INTO lol.{table} ({col_list}) SELECT {col_list} FROM {stage} "
                f"ON CONFLICT ({', '.join(key)}) {conflict}")
    return cur.rowcount


def table_columns(cur: psycopg.Cursor, table: str) -> list[str]:
    cur.execute("SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'lol' AND table_name = %s ORDER BY ordinal_position",
                (table,))
    return [r[0] for r in cur.fetchall()]


def load(database_url: str, processed: Path) -> dict[str, int]:
    tables = prepare(load_tables(processed))
    counts: dict[str, int] = {}
    with psycopg.connect(database_url) as conn, conn.cursor() as cur:
        cur.execute(read_sql("schema.sql"))
        cur.executemany("INSERT INTO lol.dim_tier_group VALUES (%s, %s, %s) "
                        "ON CONFLICT (tier_group) DO UPDATE SET label = EXCLUDED.label",
                        TIER_GROUPS)
        patches = patch_rows(tables["fact_match"])
        cur.executemany(
            "INSERT INTO lol.dim_patch VALUES (%s, %s, %s) ON CONFLICT (patch) DO UPDATE SET "
            "first_game_at = LEAST(lol.dim_patch.first_game_at, EXCLUDED.first_game_at), "
            "last_game_at = GREATEST(lol.dim_patch.last_game_at, EXCLUDED.last_game_at)",
            list(patches.itertuples(index=False, name=None)))
        for table, key in TABLES:
            df = tables[table]
            columns = [c for c in table_columns(cur, table) if c in df.columns]
            counts[table] = upsert(cur, table, key, df, columns)
            log.info("upserted %s: %d rows", table, counts[table])
        cur.execute(read_sql("views.sql"))
        cur.execute("INSERT INTO lol.load_run (source, row_counts) VALUES (%s, %s)",
                    (str(processed), json.dumps(counts)))
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lolpipe-load", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--processed", type=Path, default=None,
                        help="processed tables folder (default: DATA_DIR/processed)")
    parser.add_argument("--database-url", default=None, help="default: DATABASE_URL")
    add_server_argument(parser)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = load_settings(require_api_key=False, server=args.server)
    url = args.database_url or settings.database_url
    if not url:
        print("error: set DATABASE_URL in .env or pass --database-url", file=sys.stderr)
        return 2
    try:
        load(url, args.processed or settings.data_dir / "processed")
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except psycopg.OperationalError as exc:
        print(f"error: cannot reach the database ({exc}). Is it running? "
              "`docker compose up -d warehouse`", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
