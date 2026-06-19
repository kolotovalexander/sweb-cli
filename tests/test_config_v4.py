"""tests/test_config_v4.py — Unit tests for sweb_cli/config.py v4 helpers.

All tests are OFFLINE and write-isolated: config.py module globals
_CONFIG_FILE and _TOKEN_CACHE are monkeypatched to point under tmp_path
so no test ever touches ~/.config/sweb-cli.
"""

from __future__ import annotations

import pathlib
import stat

import pytest

import sweb_cli.config as config_mod
from sweb_cli.config import (
    _read_config_file,
    cached_token_login,
    config_file_path,
    delete_cached_token,
    read_cached_token,
    remove_config_keys,
    token_cache_path,
    write_cached_token,
    write_config,
)
from sweb_cli.errors import ConfigError


# ---------------------------------------------------------------------------
# Fixture: redirect config paths to tmp_path
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def isolate_config(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    """Redirect _CONFIG_FILE and _TOKEN_CACHE to tmp_path for every test."""
    cfg_dir = tmp_path / "sweb-cli"
    cfg_file = cfg_dir / "config.json"
    tok_cache = cfg_dir / "token.json"
    monkeypatch.setattr(config_mod, "_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(config_mod, "_CONFIG_FILE", cfg_file)
    monkeypatch.setattr(config_mod, "_TOKEN_CACHE", tok_cache)
    # Verify the monkeypatch actually redirected the helpers
    assert config_file_path() == cfg_file, "monkeypatch did not redirect config_file_path()"
    assert token_cache_path() == tok_cache, "monkeypatch did not redirect token_cache_path()"


# ---------------------------------------------------------------------------
# write_config / _read_config_file round-trip
# ---------------------------------------------------------------------------


def test_write_config_persists_keys() -> None:
    """write_config should write keys to disk, readable via _read_config_file."""
    write_config({"login": "u@example.com", "base": "https://api.sweb.ru"})
    data = _read_config_file()
    assert data["login"] == "u@example.com"
    assert data["base"] == "https://api.sweb.ru"


def test_write_config_file_permissions() -> None:
    """write_config should create config.json with mode 0600."""
    write_config({"login": "u@example.com"})
    path = config_file_path()
    assert path.exists()
    mode = path.stat().st_mode
    assert stat.S_IMODE(mode) == 0o600


def test_write_config_merges_on_second_call() -> None:
    """A second write_config call merges keys rather than overwriting."""
    write_config({"login": "a@b.com"})
    write_config({"base": "https://example.com"})
    data = _read_config_file()
    assert data["login"] == "a@b.com"
    assert data["base"] == "https://example.com"


def test_write_config_raises_on_password_key() -> None:
    """write_config must raise ConfigError when 'password' is in updates."""
    with pytest.raises(ConfigError, match="password"):
        write_config({"password": "s3cr3t"})


def test_write_config_raises_on_token_key() -> None:
    """write_config must raise ConfigError when 'token' is in updates."""
    with pytest.raises(ConfigError, match="token"):
        write_config({"token": "tok123"})


def test_write_config_raises_on_mixed_secret_and_safe_keys() -> None:
    """write_config raises if password appears alongside safe keys."""
    with pytest.raises(ConfigError):
        write_config({"login": "u@x", "password": "p"})


# ---------------------------------------------------------------------------
# write_cached_token / cached_token_login / read_cached_token / delete_cached_token
# ---------------------------------------------------------------------------


def test_write_cached_token_then_cached_token_login() -> None:
    """After write_cached_token, cached_token_login() should return the login."""
    write_cached_token("u@test.com", "tok_abc")
    assert cached_token_login() == "u@test.com"


def test_cached_token_login_none_when_no_cache() -> None:
    """cached_token_login() returns None when no token cache file exists."""
    assert cached_token_login() is None


def test_write_cached_token_file_permissions() -> None:
    """write_cached_token should write token.json with mode 0600."""
    write_cached_token("u@test.com", "tok_abc")
    path = token_cache_path()
    assert path.exists()
    mode = path.stat().st_mode
    assert stat.S_IMODE(mode) == 0o600


def test_read_cached_token_returns_token() -> None:
    """read_cached_token returns the cached token for the matching login."""
    write_cached_token("u@test.com", "tok_xyz")
    assert read_cached_token("u@test.com") == "tok_xyz"


def test_read_cached_token_wrong_login_returns_none() -> None:
    """read_cached_token returns None if cached login differs from requested."""
    write_cached_token("a@test.com", "tok_xyz")
    assert read_cached_token("b@test.com") is None


def test_delete_cached_token_first_call_returns_true() -> None:
    """delete_cached_token() returns True when a file was actually deleted."""
    write_cached_token("u@test.com", "tok_abc")
    assert delete_cached_token() is True


def test_delete_cached_token_second_call_returns_false() -> None:
    """delete_cached_token() returns False on the second call (already gone)."""
    write_cached_token("u@test.com", "tok_abc")
    delete_cached_token()
    assert delete_cached_token() is False


def test_read_cached_token_none_after_delete() -> None:
    """read_cached_token returns None after delete_cached_token."""
    write_cached_token("u@test.com", "tok_abc")
    delete_cached_token()
    assert read_cached_token("u@test.com") is None


def test_cached_token_login_none_after_delete() -> None:
    """cached_token_login() returns None after the cache has been deleted."""
    write_cached_token("u@test.com", "tok_abc")
    delete_cached_token()
    assert cached_token_login() is None


# ---------------------------------------------------------------------------
# remove_config_keys
# ---------------------------------------------------------------------------


def test_remove_config_keys_removes_only_named_keys() -> None:
    """remove_config_keys should delete only the listed keys, leave others intact."""
    write_config({"login": "u@test.com", "base": "https://api.sweb.ru"})
    remove_config_keys(["login"])
    data = _read_config_file()
    assert "login" not in data
    assert data["base"] == "https://api.sweb.ru"


def test_remove_config_keys_leaves_numeric_values() -> None:
    """remove_config_keys does not disturb non-string values like timeout."""
    write_config({"login": "u@test.com", "base": "https://api.sweb.ru"})
    # write_config stores timeout as int via json.dumps; simulate it
    import json
    import os
    path = config_file_path()
    payload = json.dumps({"login": "u@test.com", "base": "https://api.sweb.ru", "timeout": 60})
    path.write_text(payload)
    os.chmod(path, 0o600)

    remove_config_keys(["login"])
    data = _read_config_file()
    assert "login" not in data
    assert data["base"] == "https://api.sweb.ru"
    assert data["timeout"] == 60


def test_remove_config_keys_noop_on_absent_file() -> None:
    """remove_config_keys is a no-op when config.json doesn't exist."""
    remove_config_keys(["login"])  # must not raise


def test_remove_config_keys_noop_on_absent_key() -> None:
    """remove_config_keys is a no-op for keys that aren't in the config."""
    write_config({"base": "https://api.sweb.ru"})
    remove_config_keys(["login"])  # login not present — should not raise
    data = _read_config_file()
    assert data["base"] == "https://api.sweb.ru"


def test_remove_config_keys_multiple_at_once() -> None:
    """remove_config_keys can remove multiple keys in one call."""
    write_config({"login": "u@test.com", "base": "https://api.sweb.ru"})
    remove_config_keys(["login", "base"])
    data = _read_config_file()
    assert "login" not in data
    assert "base" not in data
