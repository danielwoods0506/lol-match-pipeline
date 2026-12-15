"""End-to-end collector tests against a fake Riot API (no network, no key)."""

import pytest

from lolpipe.ingest.collector import discover_matches, download_matches, sample_players
from lolpipe.ingest.riot_client import RiotNotFound
from lolpipe.ingest.state import StateStore
from lolpipe.ingest.storage import RawStore


class FakeRiot:
    """Every player has 5 matches; players in the same tier share some (duplicates)."""

    def __init__(self, missing=()):
        self.missing = set(missing)
        self.calls = {"match": 0, "timeline": 0}

    def league_entries(self, tier, division, page=1):
        if page > 1:
            return []
        return [{"puuid": f"{tier}-{division}-{i}"} for i in range(10)]

    def apex_league(self, tier):
        return [{"puuid": f"{tier}-{i}"} for i in range(10)]

    def match_ids(self, puuid, count=20, start_time=None):
        tier = puuid.split("-")[0]
        n = int(puuid.rsplit("-", 1)[1])
        return [f"NA1_{tier}_{(n + k) % 12}" for k in range(5)][:count]

    def match(self, match_id):
        self.calls["match"] += 1
        if match_id in self.missing:
            raise RiotNotFound(match_id)
        return {"info": {"gameVersion": "16.24.1", "gameDuration": 1500, "queueId": 420}}

    def timeline(self, match_id):
        self.calls["timeline"] += 1
        return {"info": {"frames": []}}


@pytest.fixture
def store(tmp_path):
    s = StateStore(tmp_path / "state.sqlite")
    yield s
    s.close()


def test_sampling_is_even_and_resumable(store):
    riot = FakeRiot()
    sample_players(riot, store, players_per_group=12)
    # 12 players over 6 tiers in iron_emerald -> 2 each; 6 each in the 2-tier groups
    assert store.player_count("GOLD") == 2
    assert store.player_count("DIAMOND") == 6
    assert store.player_count("CHALLENGER") == 6
    sample_players(riot, store, players_per_group=12)  # second run adds nothing
    assert store.player_count("GOLD") == 2


def test_discover_dedupes_and_stops_at_target(store):
    riot = FakeRiot()
    sample_players(riot, store, players_per_group=12, groups=("gm_challenger",))
    discover_matches(riot, store, target_per_group=8, groups=("gm_challenger",))
    assert store.match_count("gm_challenger") >= 8
    row = store.summary()[0]
    assert row["duplicates_seen"] > 0  # overlapping histories were counted, not re-added


def test_missing_match_is_marked_and_skipped(store, tmp_path):
    riot = FakeRiot(missing={"NA1_GONE"})
    raw = RawStore(tmp_path / "data")
    store.add_matches(["NA1_GONE", "NA1_OK"], "seed", "CHALLENGER", "gm_challenger")
    download_matches(riot, store, raw, target_per_group=5, groups=("gm_challenger",))
    statuses = dict(store.conn.execute("SELECT match_id, status FROM matches").fetchall())
    assert statuses == {"NA1_GONE": "missing", "NA1_OK": "done"}
    assert not raw.exists("matches", "NA1_GONE")


def test_download_is_balanced_and_resumable(store, tmp_path):
    riot = FakeRiot()
    raw = RawStore(tmp_path / "data")
    sample_players(riot, store, players_per_group=12)
    discover_matches(riot, store, target_per_group=6)

    download_matches(riot, store, raw, target_per_group=3)
    done = {g: store.match_count(g, ("done",)) for g in
            ("iron_emerald", "diamond_master", "gm_challenger")}
    assert done == {"iron_emerald": 3, "diamond_master": 3, "gm_challenger": 3}

    timeline_calls = riot.calls["timeline"]
    download_matches(riot, store, raw, target_per_group=3)  # already at target: no requests
    assert riot.calls["timeline"] == timeline_calls

    download_matches(riot, store, raw, target_per_group=5)  # raise target: continues
    assert store.match_count("gm_challenger", ("done",)) == 5
    match_id = store.conn.execute(
        "SELECT match_id FROM matches WHERE status='done' LIMIT 1").fetchone()[0]
    assert raw.exists("matches", match_id) and raw.exists("timelines", match_id)


def test_raw_store_roundtrip(tmp_path):
    raw = RawStore(tmp_path)
    raw.save("matches", "NA1_1", {"a": [1, 2]})
    assert raw.load("matches", "NA1_1") == {"a": [1, 2]}
    assert not list((tmp_path / "raw" / "matches").glob("*.tmp"))


def test_per_group_targets(store, tmp_path):
    riot = FakeRiot()
    raw = RawStore(tmp_path / "data")
    sample_players(riot, store, players_per_group=12)
    discover_matches(riot, store, target_per_group={"iron_emerald": 2, "diamond_master": 4,
                                                    "gm_challenger": 1})
    download_matches(riot, store, raw, target_per_group={"iron_emerald": 2,
                                                         "diamond_master": 4,
                                                         "gm_challenger": 1})
    done = {g: store.match_count(g, ("done",))
            for g in ("iron_emerald", "diamond_master", "gm_challenger")}
    assert done == {"iron_emerald": 2, "diamond_master": 4, "gm_challenger": 1}


def test_cli_add_per_group_sets_targets_from_current_counts(monkeypatch, tmp_path):
    from lolpipe.ingest import cli

    seen = {}
    monkeypatch.setenv("RIOT_API_KEY", "test")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "sample_players", lambda *a, **k: None)
    monkeypatch.setattr(cli, "discover_matches", lambda *a, **k: None)
    monkeypatch.setattr(cli, "download_matches",
                        lambda client, state, raw, target, **k: seen.update(target))
    s = StateStore(tmp_path / "collector.sqlite")
    s.add_matches(["NA1_1", "NA1_2"], "p", "GOLD", "iron_emerald")
    for m in ("NA1_1", "NA1_2"):
        s.mark_done(m, "16.24", 1500, 420)
    s.close()
    assert cli.main(["run", "--add-per-group", "5"]) == 0
    assert seen == {"iron_emerald": 7, "diamond_master": 5, "gm_challenger": 5}
