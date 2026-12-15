import pytest

from lolpipe.config import load_settings, tier_group


@pytest.mark.parametrize(
    ("tier", "group"),
    [
        ("IRON", "iron_emerald"),
        ("emerald", "iron_emerald"),
        ("DIAMOND", "diamond_master"),
        ("MASTER", "diamond_master"),
        ("GRANDMASTER", "gm_challenger"),
        (" Challenger ", "gm_challenger"),
    ],
)
def test_tier_group(tier, group):
    assert tier_group(tier) == group


def test_unknown_tier_raises():
    with pytest.raises(ValueError):
        tier_group("UNRANKED")


def test_missing_api_key_raises(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.delenv("RIOT_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        load_settings()


def test_settings_from_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RIOT_API_KEY", "test-key")
    monkeypatch.setenv("RIOT_PLATFORM", "kr")
    settings = load_settings()
    assert settings.riot_api_key == "test-key"
    assert settings.platform == "kr"
    assert settings.region == "americas"


def test_public_patch_name():
    from lolpipe.config import public_patch_name

    assert public_patch_name("16.24") == "26.24"
    assert public_patch_name("17.1") == "17.1"  # unknown major: unchanged
    assert public_patch_name("16") == "16"
