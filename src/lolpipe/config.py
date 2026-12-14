"""Settings and project-wide constants, read from the environment (.env in local dev)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RANKED_SOLO_QUEUE_ID = 420
REMAKE_MAX_SECONDS = 300
# Riot's gameEndedInEarlySurrender flag only marks remakes in current data, so an "early
# surrender" is defined by time: a normal surrender vote opens at 15:00, so an early surrender
# ends the game between 15:00 and 20:00. Surrenders before 15:00 need special conditions
# (an AFK teammate, or the end-game vote) and are flagged separately.
SURRENDER_VOTE_OPENS_SECONDS = 15 * 60
EARLY_SURRENDER_MAX_SECONDS = 20 * 60

TIER_GROUPS: dict[str, tuple[str, ...]] = {
    "iron_emerald": ("IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD"),
    "diamond_master": ("DIAMOND", "MASTER"),
    "gm_challenger": ("GRANDMASTER", "CHALLENGER"),
}


def tier_group(tier: str) -> str:
    """Return the analysis group for a Riot tier name, e.g. 'GOLD' -> 'iron_emerald'."""
    normalized = tier.strip().upper()
    for group, tiers in TIER_GROUPS.items():
        if normalized in tiers:
            return group
    raise ValueError(f"Unknown tier: {tier!r}")


@dataclass(frozen=True)
class Settings:
    riot_api_key: str
    platform: str
    region: str
    data_dir: Path
    database_url: str


def load_settings(require_api_key: bool = True) -> Settings:
    """Load settings from the environment. Raises if the API key is required but missing."""
    load_dotenv()
    api_key = os.getenv("RIOT_API_KEY", "").strip()
    if require_api_key and not api_key:
        raise RuntimeError("RIOT_API_KEY is not set. Copy .env.example to .env and add your key.")
    return Settings(
        riot_api_key=api_key,
        platform=os.getenv("RIOT_PLATFORM", "na1"),
        region=os.getenv("RIOT_REGION", "americas"),
        data_dir=Path(os.getenv("DATA_DIR", "./data")),
        database_url=os.getenv("DATABASE_URL", ""),
    )
