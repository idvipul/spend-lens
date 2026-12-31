import pytest

from spendlens.api.settings import Settings, parse_access_keys


def test_access_keys_map_each_key_to_its_user():
    keys = parse_access_keys("vipul:abcdefghijklmnop, demo:qrstuvwxyz0123456")
    assert keys == {"abcdefghijklmnop": "vipul", "qrstuvwxyz0123456": "demo"}


def test_no_keys_means_nobody_gets_in():
    assert parse_access_keys("") == {}


@pytest.mark.parametrize(
    "text", ["vipul", "vipul:short", ":abcdefghijklmnop", "a:abcdefghijklmnop,b:abcdefghijklmnop"]
)
def test_bad_access_keys_are_rejected(text):
    with pytest.raises(ValueError):
        parse_access_keys(text)


def test_settings_come_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("SPENDLENS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SPENDLENS_ACCESS_KEYS", "vipul:abcdefghijklmnop")
    monkeypatch.setenv("SPENDLENS_DAILY_UPLOADS", "5")
    settings = Settings.from_env()
    assert settings.landing_dir == tmp_path / "landing"
    assert settings.access_keys == {"abcdefghijklmnop": "vipul"}
    assert settings.daily_uploads == 5
    assert settings.docs is False
    assert settings.daily_uploads_total == 60


def test_the_api_docs_turn_on_only_with_true(monkeypatch):
    monkeypatch.setenv("SPENDLENS_DOCS", "true")
    assert Settings.from_env().docs is True
    monkeypatch.setenv("SPENDLENS_DOCS", "yes")
    assert Settings.from_env().docs is False
