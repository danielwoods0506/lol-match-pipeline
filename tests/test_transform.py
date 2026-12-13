"""Transform tests on small synthetic matches shaped like real match-v5 / timeline payloads."""

import pandas as pd

from lolpipe.ingest.storage import RawStore
from lolpipe.transform.build import build_tables, write_tables
from lolpipe.transform.parse import parse_match, parse_timeline, patch_of

# participant 1-5 on team 200 on purpose: the code must not assume 1-5 = team 100
TEAM_OF = {**{pid: 200 for pid in range(1, 6)}, **{pid: 100 for pid in range(6, 11)}}


def make_match(match_id="NA1_1", duration=1800, winner=100, surrender=False,
               riot_early_flag=False):
    participants = [
        {"participantId": pid, "teamId": TEAM_OF[pid], "puuid": f"p{pid}",
         "championName": "Ahri", "teamPosition": "MIDDLE", "win": TEAM_OF[pid] == winner,
         "kills": 1, "deaths": 1, "assists": 1, "goldEarned": 10000,
         "gameEndedInSurrender": surrender, "gameEndedInEarlySurrender": riot_early_flag}
        for pid in range(1, 11)
    ]
    return {
        "metadata": {"matchId": match_id},
        "info": {
            "gameDuration": duration, "gameVersion": "16.24.846.9498", "queueId": 420,
            "gameStartTimestamp": 1_797_000_000_000, "participants": participants,
            "teams": [{"teamId": 100, "win": winner == 100}, {"teamId": 200, "win": winner == 200}],
        },
    }


def frame(minute, events=(), gold=1000):
    return {
        "timestamp": minute * 60000 + 17,  # real frames are a few ms after the minute
        "events": list(events),
        "participantFrames": {
            str(pid): {"totalGold": gold if TEAM_OF[pid] == 100 else gold // 2, "xp": 100,
                       "minionsKilled": 5, "jungleMinionsKilled": 1}
            for pid in range(1, 11)
        },
    }


def make_timeline(match_id="NA1_1"):
    events_min1 = [
        # team 100 (participant 6) kills participant 1 (team 200)
        {"type": "CHAMPION_KILL", "timestamp": 30_000, "killerId": 6, "victimId": 1},
        # execution: killerId 0, still a kill for team 100
        {"type": "CHAMPION_KILL", "timestamp": 50_000, "killerId": 0, "victimId": 1},
    ]
    events_min2 = [
        {"type": "BUILDING_KILL", "timestamp": 70_000, "teamId": 200,
         "buildingType": "TOWER_BUILDING", "killerId": 7},
        {"type": "TURRET_PLATE_DESTROYED", "timestamp": 75_000, "teamId": 100, "killerId": 0},
        {"type": "ELITE_MONSTER_KILL", "timestamp": 80_000, "killerTeamId": 200,
         "killerId": 3, "monsterType": "DRAGON"},
        {"type": "ELITE_MONSTER_KILL", "timestamp": 90_000, "killerId": 8,
         "monsterType": "HORDE"},
        {"type": "CHAMPION_KILL", "timestamp": 100_000, "killerId": 2, "victimId": 7},
        {"type": "ITEM_PURCHASED", "timestamp": 101_000, "participantId": 2},
    ]
    return {
        "metadata": {"matchId": match_id},
        "info": {"frameInterval": 60000,
                 "frames": [frame(0), frame(1, events_min1), frame(2, events_min2, gold=3000)]},
    }


def team_rows(rows, minute):
    return {r["team_id"]: r for r in rows if r["minute"] == minute}


def test_patch_of():
    assert patch_of("16.24.846.9498") == "16.24"
    assert patch_of(None) is None


def test_parse_match_regular_game():
    row, participants = parse_match(make_match(), "diamond_master", "DIAMOND")
    assert row["winning_team_id"] == 100
    assert row["patch"] == "16.24"
    assert row["tier_group"] == "diamond_master"
    assert not row["is_remake"] and not row["ended_in_surrender"]
    assert row["surrendering_team_id"] is None
    assert len(participants) == 10
    assert participants[0]["team_id"] == 200 and participants[0]["champion_name"] == "Ahri"


def test_surrender_before_20_minutes_is_early():
    row, _ = parse_match(make_match(duration=16 * 60, winner=100, surrender=True))
    assert row["ended_in_surrender"] and row["ended_in_early_surrender"]
    assert row["surrendering_team_id"] == 200


def test_surrender_after_20_minutes_is_not_early():
    row, _ = parse_match(make_match(duration=25 * 60, winner=200, surrender=True))
    assert row["ended_in_surrender"] and not row["ended_in_early_surrender"]
    assert row["surrendering_team_id"] == 100


def test_remake_is_not_a_surrender_even_with_riot_flag():
    row, _ = parse_match(make_match(duration=90, riot_early_flag=True))
    assert row["is_remake"] and row["riot_early_surrender_flag"]
    assert not row["ended_in_surrender"] and not row["ended_in_early_surrender"]
    assert row["surrendering_team_id"] is None


def test_timeline_counters_are_cumulative_and_credited_correctly():
    rows = parse_timeline(make_timeline(), TEAM_OF)
    assert len(rows) == 6  # 3 frames x 2 teams

    m1 = team_rows(rows, 1)
    assert m1[100]["kills"] == 2  # includes the execution
    assert m1[200]["deaths"] == 2
    assert m1[200]["max_player_deaths"] == 2  # participant 1 died twice

    m2 = team_rows(rows, 2)
    assert m2[100]["towers_destroyed"] == 1  # team 200 lost the tower
    assert m2[200]["plates_destroyed"] == 1  # team 100 lost the plate
    assert m2[200]["dragons"] == 1
    assert m2[100]["grubs"] == 1  # no killerTeamId: falls back to killer's team
    assert m2[200]["kills"] == 1 and m2[100]["kills"] == 2
    assert m2[100]["max_player_deaths"] == 1


def test_timeline_resources_summed_per_team():
    m2 = team_rows(parse_timeline(make_timeline(), TEAM_OF), 2)
    assert m2[100]["total_gold"] == 5 * 3000
    assert m2[200]["total_gold"] == 5 * 1500
    assert m2[100]["cs"] == 5 * 6 and m2[100]["total_xp"] == 500


def test_build_and_write_tables(tmp_path):
    raw = RawStore(tmp_path / "data")
    for mid in ("NA1_1", "NA1_2"):
        raw.save("matches", mid, make_match(mid))
        raw.save("timelines", mid, make_timeline(mid))
    rows = [{"match_id": "NA1_1", "tier_group": "gm_challenger", "seed_tier": "CHALLENGER"},
            {"match_id": "NA1_2", "tier_group": "iron_emerald", "seed_tier": "GOLD"},
            {"match_id": "NA1_MISSING", "tier_group": "iron_emerald", "seed_tier": "GOLD"}]
    tables = build_tables(raw, rows)
    assert len(tables["fact_match"]) == 2
    assert len(tables["fact_participant"]) == 20
    assert len(tables["fact_team_minute"]) == 12

    out = tmp_path / "processed"
    write_tables(tables, out)
    reread = pd.read_parquet(out / "fact_team_minute.parquet")
    assert set(reread.columns) >= {"match_id", "team_id", "minute", "total_gold", "kills"}
    assert not list(out.glob("*.tmp"))
