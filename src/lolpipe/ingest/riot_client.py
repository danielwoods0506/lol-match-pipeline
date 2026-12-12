"""Thin Riot API client covering the endpoints the collector needs."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import requests

from lolpipe.ingest.rate_limit import RateLimiter

log = logging.getLogger(__name__)

SOLO_QUEUE = "RANKED_SOLO_5x5"
APEX_TIERS = {"MASTER": "masterleagues", "GRANDMASTER": "grandmasterleagues",
              "CHALLENGER": "challengerleagues"}
DIVISIONS = ("I", "II", "III", "IV")


class RiotAuthError(RuntimeError):
    """401/403: the key is missing, wrong, or (for development keys) expired."""


class RiotNotFound(RuntimeError):
    """404: the resource does not exist (e.g. a match that was removed)."""


class RiotClient:
    def __init__(
        self,
        api_key: str,
        platform: str = "na1",
        region: str = "americas",
        session: requests.Session | None = None,
        limiter_factory: Callable[[], RateLimiter] = RateLimiter,
        max_retries: int = 5,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 15.0,
    ) -> None:
        self.platform_host = f"https://{platform}.api.riotgames.com"
        self.region_host = f"https://{region}.api.riotgames.com"
        self.session = session or requests.Session()
        self.session.headers.update({"X-Riot-Token": api_key})
        self._limiters = {self.platform_host: limiter_factory(),
                          self.region_host: limiter_factory()}
        self.max_retries = max_retries
        self._sleep = sleep
        self.timeout = timeout

    # -- core ---------------------------------------------------------------------------------
    def _get(self, host: str, path: str, params: dict[str, Any] | None = None) -> Any:
        limiter = self._limiters[host]
        url = host + path
        for attempt in range(self.max_retries + 1):
            limiter.acquire()
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                if attempt == self.max_retries:
                    raise
                delay = min(60.0, 2.0**attempt)
                log.warning("Network error on %s (%s); retrying in %.0fs", path, exc, delay)
                self._sleep(delay)
                continue

            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                raise RiotAuthError(
                    f"HTTP {resp.status_code} for {path}. The API key is missing, invalid "
                    "or expired (development keys expire every 24h). Update RIOT_API_KEY in "
                    ".env and run the same command again; it resumes where it stopped."
                )
            if resp.status_code == 404:
                raise RiotNotFound(path)
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", 10))
                log.warning("429 rate limited on %s; waiting %.0fs", path, retry_after)
                limiter.pause(retry_after)
                continue
            if resp.status_code >= 500 and attempt < self.max_retries:
                delay = min(60.0, 2.0**attempt)
                log.warning("HTTP %s on %s; retrying in %.0fs", resp.status_code, path, delay)
                self._sleep(delay)
                continue
            resp.raise_for_status()
        raise RuntimeError(f"Giving up on {path} after {self.max_retries} retries")

    # -- league-v4 (platform routing) ---------------------------------------------------------
    def league_entries(self, tier: str, division: str, page: int = 1) -> list[dict]:
        path = f"/lol/league/v4/entries/{SOLO_QUEUE}/{tier}/{division}"
        return self._get(self.platform_host, path, {"page": page})

    def apex_league(self, tier: str) -> list[dict]:
        path = f"/lol/league/v4/{APEX_TIERS[tier]}/by-queue/{SOLO_QUEUE}"
        return self._get(self.platform_host, path).get("entries", [])

    # -- match-v5 (regional routing) ----------------------------------------------------------
    def match_ids(self, puuid: str, count: int = 20, queue: int = 420,
                  start_time: int | None = None) -> list[str]:
        params: dict[str, Any] = {"queue": queue, "type": "ranked", "start": 0, "count": count}
        if start_time is not None:
            params["startTime"] = start_time
        path = f"/lol/match/v5/matches/by-puuid/{puuid}/ids"
        return self._get(self.region_host, path, params)

    def match(self, match_id: str) -> dict:
        return self._get(self.region_host, f"/lol/match/v5/matches/{match_id}")

    def timeline(self, match_id: str) -> dict:
        return self._get(self.region_host, f"/lol/match/v5/matches/{match_id}/timeline")
