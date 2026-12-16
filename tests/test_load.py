"""Warehouse loader tests against a real Postgres.

Set LOLPIPE_TEST_DATABASE_URL to a throwaway database (CI starts one as a service); the tests
drop and recreate the `lol` schema in it. Skipped when the variable is not set.
"""

import os

import pandas as pd
import pytest

from lolpipe.transform.build import write_tables

psycopg = pytest.importorskip("psycopg")
URL = os.environ.get("LOLPIPE_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="LOLPIPE_TEST_DATABASE_URL not set")


@pytest.fixture
def processed(tmp_path):
    from lolpipe.ingest.storage import RawStore
    from lolpipe.transform.build import build_tables
    from tests.test_transform import make_match, make_timeline

    raw = RawStore(tmp_path / "data")
    rows = []
    for i, (duration, surrender) in enumerate([(1800, False), (16 * 60, True)]):
        mid = f"NA1_{i}"
        raw.save("matches", mid, make_match(mid, duration=duration, surrender=surrender))
        raw.save("timelines", mid, make_timeline(mid, end_minutes=duration / 60))
        rows.append({"match_id": mid, "tier_group": "gm_challenger", "seed_tier": "CHALLENGER"})
    out = tmp_path / "processed"
    write_tables(build_tables(raw, rows), out)
    return out


@pytest.fixture
def db():
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS lol CASCADE")
        yield conn


def count(db, table):
    return db.execute(f"SELECT count(*) FROM lol.{table}").fetchone()[0]


def test_load_creates_schema_and_rows(db, processed):
    from lolpipe.load.warehouse import load

    load(URL, processed)
    assert count(db, "fact_match") == 2
    assert count(db, "fact_team") == 4
    assert count(db, "fact_participant") == 20
    assert count(db, "fact_team_minute") == 16
    platform, start = db.execute(
        "SELECT platform, game_start FROM lol.fact_match WHERE match_id = 'NA1_0'").fetchone()
    assert platform == "na1" and start.year >= 2026
    # the end-of-game frame has no minute, and the check constraint holds
    assert db.execute("SELECT count(*) FROM lol.fact_team_minute "
                      "WHERE is_final_frame AND minute IS NULL").fetchone()[0] == 4


def test_load_is_idempotent_and_updates(db, processed):
    from lolpipe.load.warehouse import load

    load(URL, processed)
    load(URL, processed)
    assert count(db, "fact_team_minute") == 16
    assert count(db, "load_run") == 2

    fm = pd.read_parquet(processed / "fact_match.parquet")
    fm.loc[fm.match_id == "NA1_0", "seed_tier"] = "GRANDMASTER"
    fm.to_parquet(processed / "fact_match.parquet")
    load(URL, processed)
    assert db.execute("SELECT seed_tier FROM lol.fact_match WHERE match_id = 'NA1_0'"
                      ).fetchone()[0] == "GRANDMASTER"
    assert count(db, "fact_match") == 2


def test_a_missing_winner_does_not_turn_the_column_into_floats(db, processed):
    from lolpipe.load.warehouse import load

    fm = pd.read_parquet(processed / "fact_match.parquet")
    fm["winning_team_id"] = fm.winning_team_id.astype(float).where(fm.match_id != "NA1_0")
    fm.to_parquet(processed / "fact_match.parquet")
    load(URL, processed)
    assert db.execute("SELECT winning_team_id FROM lol.fact_match ORDER BY match_id"
                      ).fetchall() == [(None,), (100,)]


def test_views_answer_the_analysis_questions(db, processed):
    from lolpipe.load.warehouse import load

    load(URL, processed)
    rows = db.execute("SELECT tier_group, games FROM lol.v_surrender_rates").fetchall()
    assert rows == [("gm_challenger", 2)]
    # synthetic timelines stop before 15:00, so no game has a 15-minute lead
    assert count(db, "v_leads_at_15") == 0
    assert db.execute("SELECT count(*) FROM lol.v_stomp_rates").fetchone()[0] == 0


def test_constraints_reject_bad_rows(db, processed):
    from lolpipe.load.warehouse import load

    load(URL, processed)
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("UPDATE lol.fact_team_minute SET minute = NULL WHERE NOT is_final_frame")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        db.execute("INSERT INTO lol.fact_team (match_id, team_id, win) VALUES ('NA1_X', 100, true)")
