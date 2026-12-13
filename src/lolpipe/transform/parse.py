"""Pure functions that turn one raw match + timeline into table rows.

No I/O here, so every rule is easy to unit-test. Column meanings are documented in
docs/data_dictionary.md.
"""

from __future__ import annotations

from typing import Any

from lolpipe.config import EARLY_SURRENDER_MAX_SECONDS, REMAKE_MAX_SECONDS

TEAMS = (100, 200)
PARTICIPANT_FIELDS = {
    "participantId": "participant_id",
    "teamId": "team_id",
    "puuid": "puuid",
    "championName": "champion_name",
    "teamPosition": "team_position",
    "win": "win",
    "kills": "kills",
    "deaths": "deaths",
    "assists": "assists",
    "goldEarned": "gold_earned",
    "totalMinionsKilled": "minions_killed",
    "neutralMinionsKilled": "jungle_minions_killed",
    "visionScore": "vision_score",
    "champLevel": "champ_level",
    "totalDamageDealtToChampions": "damage_to_champions",
}
MONSTER_COLUMNS = {"DRAGON": "dragons", "RIFTHERALD": "heralds", "HORDE": "grubs",
                   "BARON_NASHOR": "barons"}
TEAM_MINUTE_COUNTERS = ("kills", "towers_destroyed", "inhibitors_destroyed", "plates_destroyed",
                        *MONSTER_COLUMNS.values())


def patch_of(game_version: str | None) -> str | None:
    """'16.24.846.9498' -> '16.24'."""
    if not game_version:
        return None
    return ".".join(game_version.split(".")[:2])


def other(team_id: int) -> int:
    return 200 if team_id == 100 else 100


def parse_match(match: dict[str, Any], tier_group: str | None = None,
                seed_tier: str | None = None) -> tuple[dict, list[dict]]:
    """Return (fact_match row, fact_participant rows)."""
    info = match["info"]
    match_id = match["metadata"]["matchId"]
    participants = info["participants"]
    teams = {t["teamId"]: t for t in info.get("teams", [])}

    winner = next((tid for tid, t in teams.items() if t.get("win")), None)
    if winner is None:
        winner = next((p["teamId"] for p in participants if p.get("win")), None)

    duration = int(info.get("gameDuration") or 0)
    riot_early_flag = any(p.get("gameEndedInEarlySurrender") for p in participants)
    is_remake = duration < REMAKE_MAX_SECONDS
    surrendered = (not is_remake) and any(p.get("gameEndedInSurrender") for p in participants)
    early_surrender = surrendered and duration < EARLY_SURRENDER_MAX_SECONDS
    # the team that surrenders loses
    surrendering_team = other(winner) if surrendered and winner is not None else None

    match_row = {
        "match_id": match_id,
        "tier_group": tier_group,
        "seed_tier": seed_tier,
        "queue_id": info.get("queueId"),
        "game_version": info.get("gameVersion"),
        "patch": patch_of(info.get("gameVersion")),
        "game_start_ms": info.get("gameStartTimestamp"),
        "game_duration_s": duration,
        "winning_team_id": winner,
        "is_remake": is_remake,
        "ended_in_surrender": surrendered,
        "ended_in_early_surrender": early_surrender,
        "surrendering_team_id": surrendering_team,
        "riot_early_surrender_flag": riot_early_flag,
    }

    participant_rows = []
    for p in participants:
        row = {"match_id": match_id}
        for src, dst in PARTICIPANT_FIELDS.items():
            row[dst] = p.get(src)
        participant_rows.append(row)
    return match_row, participant_rows


def parse_timeline(timeline: dict[str, Any], team_of: dict[int, int]) -> list[dict]:
    """Return fact_team_minute rows: one per team per timeline frame (≈ per minute).

    `team_of` maps participantId -> teamId (from the match data, not assumed 1-5 / 6-10).
    Counters are cumulative up to and including the frame's timestamp.
    """
    info = timeline["info"]
    match_id = timeline["metadata"]["matchId"]
    frames = info["frames"]

    events = sorted(
        (e for f in frames for e in f.get("events", []) if _team_credit(e, team_of)),
        key=lambda e: e["timestamp"],
    )
    totals = {t: dict.fromkeys(TEAM_MINUTE_COUNTERS, 0) for t in TEAMS}
    player_deaths = dict.fromkeys(team_of, 0)
    rows: list[dict] = []
    i = 0
    for frame in frames:
        ts = frame["timestamp"]
        while i < len(events) and events[i]["timestamp"] <= ts:
            event = events[i]
            team, column = _team_credit(event, team_of)
            totals[team][column] += 1
            if event["type"] == "CHAMPION_KILL" and event.get("victimId") in player_deaths:
                player_deaths[event["victimId"]] += 1
            i += 1

        minute = round(ts / 60000)
        per_team = {t: {"total_gold": 0, "total_xp": 0, "cs": 0} for t in TEAMS}
        for pid_str, pf in frame["participantFrames"].items():
            team = team_of.get(int(pid_str))
            if team is None:
                continue
            per_team[team]["total_gold"] += pf.get("totalGold", 0)
            per_team[team]["total_xp"] += pf.get("xp", 0)
            per_team[team]["cs"] += pf.get("minionsKilled", 0) + pf.get("jungleMinionsKilled", 0)

        for team in TEAMS:
            deaths_by_player = [d for pid, d in player_deaths.items() if team_of[pid] == team]
            rows.append({
                "match_id": match_id,
                "team_id": team,
                "minute": minute,
                "timestamp_ms": ts,
                **per_team[team],
                **totals[team],
                "deaths": totals[other(team)]["kills"],
                "max_player_deaths": max(deaths_by_player, default=0),
            })
    return rows


def _team_credit(event: dict, team_of: dict[int, int]) -> tuple[int, str] | None:
    """Which team gets credit for an event, and which counter it increments."""
    kind = event.get("type")
    if kind == "CHAMPION_KILL":
        victim_team = team_of.get(event.get("victimId"))
        # credit by victim so executions (killerId 0: tower/minion) still count
        return (other(victim_team), "kills") if victim_team else None
    if kind == "BUILDING_KILL":
        owner = event.get("teamId")  # team that LOST the building
        column = {"TOWER_BUILDING": "towers_destroyed",
                  "INHIBITOR_BUILDING": "inhibitors_destroyed"}.get(event.get("buildingType"))
        return (other(owner), column) if owner in TEAMS and column else None
    if kind == "TURRET_PLATE_DESTROYED":
        owner = event.get("teamId")
        return (other(owner), "plates_destroyed") if owner in TEAMS else None
    if kind == "ELITE_MONSTER_KILL":
        column = MONSTER_COLUMNS.get(event.get("monsterType"))
        team = event.get("killerTeamId") or team_of.get(event.get("killerId"))
        return (team, column) if team in TEAMS and column else None
    return None
