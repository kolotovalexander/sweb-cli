"""tests/test_auth.py — Unit tests for sweb_cli/commands/auth.py.

All tests are OFFLINE — no network calls are made. Config paths are
monkeypatched to tmp_path so no test touches ~/.config/sweb-cli.
SwebClient is monkeypatched inside cmd_login tests to avoid real get_token.
"""

from __future__ import annotations

import argparse
import pathlib
import sys
from typing import Any

import pytest

import sweb_cli.config as config_mod
from sweb_cli.cli import build_parser
from sweb_cli.config import (
    _read_config_file,
    config_file_path,
    token_cache_path,
    write_cached_token,
    write_config,
)
from sweb_cli.errors import AuthError, ConfigError


# ---------------------------------------------------------------------------
# Fixtures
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
    # Sanity-check the monkeypatch
    assert config_file_path() == cfg_file, "monkeypatch did not redirect config_file_path()"
    assert token_cache_path() == tok_cache, "monkeypatch did not redirect token_cache_path()"


class FakeClient:
    """Minimal fake client with resolved credential attributes and a .call() method."""

    def __init__(
        self,
        login: str | None = "u@t.test",
        password: str | None = "t3stPw",
        base: str = "https://api.sweb.ru",
        timeout: int = 30,
        call_return: Any = None,
        call_raises: Exception | None = None,
    ) -> None:
        self.login = login
        self.password = password
        self.base = base
        self.timeout = timeout
        self._call_return = call_return
        self._call_raises = call_raises

    def call(self, section: str, method: str, params: dict[str, Any] | None = None) -> Any:
        if self._call_raises is not None:
            raise self._call_raises
        return self._call_return


def _parse(argv: list[str]) -> argparse.Namespace:
    """Parse argv through the full CLI parser and return the Namespace."""
    return build_parser().parse_args(argv)


@pytest.fixture()
def fake_sweb_client_cls(monkeypatch: pytest.MonkeyPatch):
    """Patch sweb_cli.commands.auth.SwebClient with a fake that records get_token calls.

    Returns a list that collects the login passed to each get_token() call.
    """
    calls: list[str] = []

    class _FakeSwebClient:
        def __init__(self, login: str, password: str, base: str, timeout: int) -> None:
            self.login = login
            self.password = password
            self.base = base
            self.timeout = timeout

        def get_token(self) -> str:
            calls.append(self.login)
            return "fake_bearer_token"

    monkeypatch.setattr("sweb_cli.commands.auth.SwebClient", _FakeSwebClient)
    return calls


# ---------------------------------------------------------------------------
# auth status — basic (no --check)
# ---------------------------------------------------------------------------


def test_status_basic_returns_expected_keys() -> None:
    """cmd_status returns all expected top-level keys."""
    client = FakeClient(login="u@t.test")
    args = _parse(["auth", "status"])
    result = args.func(client, args)

    assert "resolved_login" in result
    assert "has_cached_token" in result
    assert "cached_token_login" in result
    assert "token_usable_without_password" in result
    assert "env" in result
    assert isinstance(result["env"], dict)
    assert set(result["env"].keys()) == {"SWEB_LOGIN", "SWEB_PASSWORD", "SWEB_TOKEN"}


def test_status_no_cache() -> None:
    """cmd_status: no cached token → has_cached_token=False, usable=False."""
    client = FakeClient(login="u@t.test")
    args = _parse(["auth", "status"])
    result = args.func(client, args)

    assert result["resolved_login"] == "u@t.test"
    assert result["has_cached_token"] is False
    assert result["cached_token_login"] is None
    assert result["token_usable_without_password"] is False


def test_status_with_cached_token_same_login() -> None:
    """cmd_status reflects cached token when login matches."""
    write_cached_token("u@t.test", "bTok1234")
    client = FakeClient(login="u@t.test")
    args = _parse(["auth", "status"])
    result = args.func(client, args)

    assert result["has_cached_token"] is True
    assert result["cached_token_login"] == "u@t.test"
    assert result["token_usable_without_password"] is True


def test_status_cached_token_login_mismatch_not_usable() -> None:
    """token_usable_without_password is False when cached login != resolved login."""
    write_cached_token("other@test.com", "bTok1234")
    client = FakeClient(login="u@t.test")
    args = _parse(["auth", "status"])
    result = args.func(client, args)

    assert result["has_cached_token"] is True
    assert result["token_usable_without_password"] is False


# ---------------------------------------------------------------------------
# auth status --check
# ---------------------------------------------------------------------------


def test_status_check_ok() -> None:
    """status --check: result['check'] == 'ok' when client.call returns successfully."""
    client = FakeClient(login="u@t.test", call_return={})
    args = _parse(["auth", "status", "--check"])
    result = args.func(client, args)

    assert "check" in result
    assert result["check"] == "ok"


def test_status_check_auth_failed() -> None:
    """status --check: result['check'] starts with 'auth-failed' on AuthError."""
    client = FakeClient(login="u@t.test", call_raises=AuthError("token expired"))
    args = _parse(["auth", "status", "--check"])
    result = args.func(client, args)

    assert "check" in result
    assert result["check"].startswith("auth-failed")


# ---------------------------------------------------------------------------
# auth login
# ---------------------------------------------------------------------------


def test_login_returns_ok_status(fake_sweb_client_cls: list[str]) -> None:
    """cmd_login returns status ok with the resolved login."""
    client = FakeClient(login="u@x", password="t3stPw")
    args = _parse(["auth", "login", "--login", "u@x"])
    result = args.func(client, args)

    assert result["status"] == "ok"
    assert result["login"] == "u@x"


def test_login_get_token_is_called(fake_sweb_client_cls: list[str]) -> None:
    """cmd_login must call get_token() on the newly created SwebClient."""
    client = FakeClient(login="u@x", password="t3stPw")
    args = _parse(["auth", "login", "--login", "u@x"])
    args.func(client, args)

    assert len(fake_sweb_client_cls) == 1
    assert fake_sweb_client_cls[0] == "u@x"


def test_login_persists_login_to_config(fake_sweb_client_cls: list[str]) -> None:
    """cmd_login writes the login to config.json by default."""
    client = FakeClient(login="u@x", password="t3stPw")
    args = _parse(["auth", "login", "--login", "u@x"])
    result = args.func(client, args)

    assert result["login_persisted"] is True
    data = _read_config_file()
    assert data.get("login") == "u@x"


def test_login_no_save_login_does_not_persist(fake_sweb_client_cls: list[str]) -> None:
    """cmd_login with --no-save-login does NOT write login to config.json."""
    client = FakeClient(login="u@x", password="t3stPw")
    args = _parse(["auth", "login", "--login", "u@x", "--no-save-login"])
    result = args.func(client, args)

    assert result["login_persisted"] is False
    data = _read_config_file()
    assert "login" not in data


def test_login_no_login_non_tty_raises_config_error(
    monkeypatch: pytest.MonkeyPatch,
    fake_sweb_client_cls: list[str],
) -> None:
    """cmd_login raises ConfigError when no login is available and stdin is not a TTY."""
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    # client.login is None so resolution falls through to TTY check
    client = FakeClient(login=None, password=None)
    args = _parse(["auth", "login"])  # no --login flag

    with pytest.raises(ConfigError, match="TTY"):
        args.func(client, args)


# ---------------------------------------------------------------------------
# auth logout
# ---------------------------------------------------------------------------


def test_logout_removes_cached_token_file() -> None:
    """cmd_logout deletes the token cache and returns logged_out=True."""
    write_cached_token("u@t.test", "bTok1234")
    args = _parse(["auth", "logout"])
    client = FakeClient()
    result = args.func(client, args)

    assert result["logged_out"] is True
    assert result["forgot_login"] is False
    assert not token_cache_path().exists()


def test_logout_no_cache_returns_logged_out_false() -> None:
    """cmd_logout returns logged_out=False when no token was cached."""
    args = _parse(["auth", "logout"])
    client = FakeClient()
    result = args.func(client, args)

    assert result["logged_out"] is False


def test_logout_forget_removes_login_from_config() -> None:
    """auth logout --forget also removes login from config.json."""
    write_config({"login": "u@t.test"})
    write_cached_token("u@t.test", "bTok1234")

    args = _parse(["auth", "logout", "--forget"])
    client = FakeClient()
    result = args.func(client, args)

    assert result["logged_out"] is True
    assert result["forgot_login"] is True
    data = _read_config_file()
    assert "login" not in data
    assert not token_cache_path().exists()
