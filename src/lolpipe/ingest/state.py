"""Collector state in SQLite, so a run can stop at any point and resume later.

`players`: who we sampled, from which tier, and whether their match IDs were fetched.
`matches`: every discovered match ID, the tier group it was found through (first seen wins),
how many times it was seen again (duplicates), and its download status.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    puuid        TEXT PRIMARY KEY,
    tier         TEXT NOT NULL,
    division     TEXT,
    tier_group   TEXT NOT NULL,
    sampled_at   REAL NOT NULL,
    discovered_at REAL
);
CREATE TABLE IF NOT EXISTS matches (
    match_id      TEXT PRIMARY KEY,
    seed_puuid    TEXT NOT NULL,
    seed_tier     TEXT NOT NULL,
    tier_group    TEXT NOT NULL,
    seen_count    INTEGER NOT NULL DEFAULT 1,
    status        TEXT NOT NULL DEFAULT 'pending',  -- pending | done | missing
    discovered_at REAL NOT NULL,
    downloaded_at REAL,
    game_version  TEXT,
    game_duration INTEGER,
    queue_id      INTEGER
);
CREATE INDEX IF NOT EXISTS idx_matches_group_status ON matches (tier_group, status);
"""


class StateStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # -- players ------------------------------------------------------------------------------
    def add_player(self, puuid: str, tier: str, division: str | None, tier_group: str) -> bool:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO players (puuid, tier, division, tier_group, sampled_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (puuid, tier, division, tier_group, time.time()),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def player_count(self, tier: str) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM players WHERE tier = ?", (tier,)).fetchone()
        return row[0]

    def undiscovered_players(self, tier_group: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM players WHERE tier_group = ? AND discovered_at IS NULL "
            "ORDER BY sampled_at",
            (tier_group,),
        ).fetchall()

    def mark_player_discovered(self, puuid: str) -> None:
        self.conn.execute(
            "UPDATE players SET discovered_at = ? WHERE puuid = ?", (time.time(), puuid)
        )
        self.conn.commit()

    # -- matches ------------------------------------------------------------------------------
    def add_matches(self, match_ids: list[str], seed_puuid: str, seed_tier: str,
                    tier_group: str) -> int:
        """Insert new match IDs; bump seen_count for ones we already have. Returns # new."""
        new = 0
        now = time.time()
        for match_id in match_ids:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO matches "
                "(match_id, seed_puuid, seed_tier, tier_group, discovered_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (match_id, seed_puuid, seed_tier, tier_group, now),
            )
            if cur.rowcount == 1:
                new += 1
            else:
                self.conn.execute(
                    "UPDATE matches SET seen_count = seen_count + 1 WHERE match_id = ?",
                    (match_id,),
                )
        self.conn.commit()
        return new

    def match_count(self, tier_group: str, statuses: tuple[str, ...] = ("pending", "done")) -> int:
        marks = ",".join("?" * len(statuses))
        row = self.conn.execute(
            f"SELECT COUNT(*) FROM matches WHERE tier_group = ? AND status IN ({marks})",
            (tier_group, *statuses),
        ).fetchone()
        return row[0]

    def pending_matches(self, tier_group: str, limit: int) -> list[str]:
        rows = self.conn.execute(
            "SELECT match_id FROM matches WHERE tier_group = ? AND status = 'pending' "
            "ORDER BY discovered_at LIMIT ?",
            (tier_group, limit),
        ).fetchall()
        return [r[0] for r in rows]

    def mark_done(self, match_id: str, game_version: str | None, game_duration: int | None,
                  queue_id: int | None) -> None:
        self.conn.execute(
            "UPDATE matches SET status = 'done', downloaded_at = ?, game_version = ?, "
            "game_duration = ?, queue_id = ? WHERE match_id = ?",
            (time.time(), game_version, game_duration, queue_id, match_id),
        )
        self.conn.commit()

    def mark_missing(self, match_id: str) -> None:
        self.conn.execute("UPDATE matches SET status = 'missing' WHERE match_id = ?", (match_id,))
        self.conn.commit()

    def summary(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT tier_group, "
            "  SUM(status = 'done') AS done, SUM(status = 'pending') AS pending, "
            "  SUM(status = 'missing') AS missing, SUM(seen_count - 1) AS duplicates_seen "
            "FROM matches GROUP BY tier_group ORDER BY tier_group"
        ).fetchall()
