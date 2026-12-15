"""Collection steps: sample players -> discover match IDs -> download match + timeline.

Every step reads and writes the SQLite state, so each one can be stopped (Ctrl+C, key expiry,
computer restart) and run again to continue where it left off.
"""

from __future__ import annotations

import logging
import math
import random
import time

from lolpipe.config import TIER_GROUPS
from lolpipe.ingest.riot_client import APEX_TIERS, DIVISIONS, RiotClient, RiotNotFound
from lolpipe.ingest.state import StateStore
from lolpipe.ingest.storage import RawStore

log = logging.getLogger(__name__)

MAX_PAGES_PER_DIVISION = 5

Target = int | dict[str, int]


def target_for(target: Target, group: str) -> int:
    """A target is one number for every group, or a number per group."""
    return target[group] if isinstance(target, dict) else target


def sample_players(client: RiotClient, state: StateStore, players_per_group: int,
                   seed: int = 42, groups: tuple[str, ...] = tuple(TIER_GROUPS)) -> None:
    """Sample players evenly per tier (and per division within a tier)."""
    rng = random.Random(seed)
    for group in groups:
        tiers = TIER_GROUPS[group]
        per_tier = math.ceil(players_per_group / len(tiers))
        for tier in tiers:
            need = per_tier - state.player_count(tier)
            if need <= 0:
                continue
            if tier in APEX_TIERS:
                buckets = {None: [e for e in client.apex_league(tier) if e.get("puuid")]}
            else:
                per_div = math.ceil(need / len(DIVISIONS))
                buckets = {div: _division_entries(client, tier, div, per_div)
                           for div in DIVISIONS}
            per_bucket = math.ceil(need / len(buckets))
            added = 0
            for division, entries in buckets.items():
                rng.shuffle(entries)
                for entry in entries[:per_bucket]:
                    if added >= need:
                        break
                    if state.add_player(entry["puuid"], tier, division, group):
                        added += 1
            log.info("sampled %d %s players (%s)", added, tier, group)


def _division_entries(client: RiotClient, tier: str, division: str, want: int) -> list[dict]:
    """Fetch enough league pages to sample `want` players from, with some slack."""
    entries: list[dict] = []
    for page in range(1, MAX_PAGES_PER_DIVISION + 1):
        batch = client.league_entries(tier, division, page)
        if not batch:
            break
        entries.extend(e for e in batch if e.get("puuid"))
        if len(entries) >= want * 3:
            break
    return entries


def discover_matches(client: RiotClient, state: StateStore, target_per_group: Target,
                     matches_per_player: int = 20, start_time: int | None = None,
                     groups: tuple[str, ...] = tuple(TIER_GROUPS)) -> None:
    """Collect ranked solo match IDs from sampled players until each group has enough."""
    for group in groups:
        target = target_for(target_per_group, group)
        for player in state.undiscovered_players(group):
            if state.match_count(group) >= target:
                break
            try:
                ids = client.match_ids(player["puuid"], count=matches_per_player,
                                       start_time=start_time)
            except RiotNotFound:
                ids = []
            new = state.add_matches(ids, player["puuid"], player["tier"], group)
            state.mark_player_discovered(player["puuid"])
            log.debug("%s: %d ids, %d new", player["tier"], len(ids), new)
        have = state.match_count(group)
        if have < target:
            log.warning("%s has %d/%d match IDs and no players left; sample more players "
                        "(raise --players-per-group)", group, have, target)
        else:
            log.info("%s: %d match IDs discovered", group, have)


def download_matches(client: RiotClient, state: StateStore, raw: RawStore,
                     target_per_group: Target, groups: tuple[str, ...] = tuple(TIER_GROUPS),
                     log_every: int = 25) -> int:
    """Download match + timeline, one match per group in turn so groups stay balanced."""
    downloaded = 0
    started = time.monotonic()
    while True:
        progressed = False
        for group in groups:
            if state.match_count(group, ("done",)) >= target_for(target_per_group, group):
                continue
            pending = state.pending_matches(group, limit=1)
            if not pending:
                continue
            match_id = pending[0]
            try:
                if raw.exists("matches", match_id):
                    match = raw.load("matches", match_id)
                else:
                    match = client.match(match_id)
                    raw.save("matches", match_id, match)
                if not raw.exists("timelines", match_id):
                    raw.save("timelines", match_id, client.timeline(match_id))
            except RiotNotFound:
                state.mark_missing(match_id)
                progressed = True
                continue
            info = match.get("info", {})
            state.mark_done(match_id, info.get("gameVersion"), info.get("gameDuration"),
                            info.get("queueId"))
            downloaded += 1
            progressed = True
            if downloaded % log_every == 0:
                rate = downloaded / max(1e-9, time.monotonic() - started) * 3600
                log.info("downloaded %d matches this run (~%.0f/hour)", downloaded, rate)
        if not progressed:
            break
    log.info("download finished: %d new matches this run", downloaded)
    return downloaded
