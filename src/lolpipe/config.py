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


# The match API reports the client version (gameVersion "16.24.x"); Riot's public patch notes
# use a year-based name for the same patch ("26.24"). Only the major number differs.
PUBLIC_PATCH_MAJOR = {"16": "26"}


def public_patch_name(patch: str) -> str:
    """'16.24' -> '26.24' (public patch name); unknown majors are returned unchanged."""
    major, _, minor = patch.partition(".")
    return f"{PUBLIC_PATCH_MAJOR.get(major, major)}.{minor}" if minor else patch


# Riot routing per server: (platform host for league-v4, regional host for match-v5)
SERVERS: dict[str, tuple[str, str]] = {
    "na": ("na1", "americas"),
    "kr": ("kr", "asia"),
    "euw": ("euw1", "europe"),
}
DEFAULT_SERVER = "na"


def server_data_dir(base: Path, server: str | None) -> Path:
    """NA keeps the original layout (data/); other servers get their own folder (data/kr/)."""
    return base if server in (None, DEFAULT_SERVER) else base / server


def server_results_dir(server: str | None) -> Path:
    return Path("results") if server in (None, DEFAULT_SERVER) else Path("results") / server


def add_server_argument(parser) -> None:
    parser.add_argument("--server", choices=sorted(SERVERS), default=None,
                        help="Riot server to work on (default: na, or RIOT_PLATFORM/RIOT_REGION "
                             "from .env). Non-NA data lives in DATA_DIR/<server>/")


@dataclass(frozen=True)
class Settings:
    riot_api_key: str
    platform: str
    region: str
    data_dir: Path
    database_url: str


def load_settings(require_api_key: bool = True, server: str | None = None) -> Settings:
    """Load settings from the environment. Raises if the API key is required but missing.

    With `server`, routing comes from SERVERS and the data folder is DATA_DIR/<server>
    (DATA_DIR itself for NA).
    """
    load_dotenv()
    api_key = os.getenv("RIOT_API_KEY", "").strip()
    if require_api_key and not api_key:
        raise RuntimeError("RIOT_API_KEY is not set. Copy .env.example to .env and add your key.")
    if server is not None and server not in SERVERS:
        raise ValueError(f"Unknown server {server!r}; choose from {sorted(SERVERS)}")
    platform, region = SERVERS[server] if server else (
        os.getenv("RIOT_PLATFORM", "na1"), os.getenv("RIOT_REGION", "americas"))
    return Settings(
        riot_api_key=api_key,
        platform=platform,
        region=region,
        data_dir=server_data_dir(Path(os.getenv("DATA_DIR", "./data")), server),
        database_url=os.getenv("DATABASE_URL", ""),
    )
