import pytest

from lolpipe.ingest.rate_limit import RateLimiter
from lolpipe.ingest.riot_client import RiotAuthError, RiotClient, RiotNotFound


class FakeResponse:
    def __init__(self, status, payload=None, headers=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return self.responses.pop(0)


def make_client(responses):
    sleeps = []
    session = FakeSession(responses)
    client = RiotClient(
        "key", "na1", "americas", session=session,
        limiter_factory=lambda: RateLimiter(sleep=sleeps.append),
        sleep=sleeps.append,
    )
    return client, session, sleeps


def test_sets_token_and_uses_regional_host():
    client, session, _ = make_client([FakeResponse(200, ["NA1_1"])])
    assert client.match_ids("abc", count=5) == ["NA1_1"]
    url, params = session.calls[0]
    assert session.headers["X-Riot-Token"] == "key"
    assert url == "https://americas.api.riotgames.com/lol/match/v5/matches/by-puuid/abc/ids"
    assert params["queue"] == 420 and params["count"] == 5


def test_league_entries_use_platform_host():
    client, session, _ = make_client([FakeResponse(200, [])])
    client.league_entries("GOLD", "II", page=3)
    url, params = session.calls[0]
    assert url.startswith("https://na1.api.riotgames.com/lol/league/v4/entries/RANKED_SOLO_5x5")
    assert params == {"page": 3}


def test_429_waits_retry_after_then_succeeds():
    client, session, sleeps = make_client(
        [FakeResponse(429, headers={"Retry-After": "3"}), FakeResponse(200, {"ok": 1})]
    )
    assert client.match("NA1_1") == {"ok": 1}
    assert 3.0 in sleeps
    assert len(session.calls) == 2


def test_5xx_is_retried():
    client, _, _ = make_client([FakeResponse(503), FakeResponse(200, {"ok": 1})])
    assert client.timeline("NA1_1") == {"ok": 1}


def test_expired_key_raises_auth_error():
    client, _, _ = make_client([FakeResponse(403)])
    with pytest.raises(RiotAuthError):
        client.match("NA1_1")


def test_404_raises_not_found():
    client, _, _ = make_client([FakeResponse(404)])
    with pytest.raises(RiotNotFound):
        client.match("NA1_404")
