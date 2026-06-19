"""tests/test_sections.py — Unit tests for commands/sections.py (catalog-driven section commands).

All tests are OFFLINE — no network calls are made. A fake client records calls
and returns canned data. Parser is built via build_parser() from cli.py.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

import pytest

from sweb_cli.cli import build_parser
from sweb_cli.commands.sections import (
    SECTION_ALIASES,
    _coerce,
    _dest_for,
    _tokens,
    is_destructive,
)
from sweb_cli.errors import ConfigError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class FakeClient:
    """Minimal fake client that records calls and returns a sentinel value."""

    def __init__(self, return_value: Any = None) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.return_value = return_value

    def call(self, section: str, method: str, params: dict[str, Any]) -> Any:
        self.calls.append((section, method, params))
        return self.return_value

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def assert_called_once_with(self, section: str, method: str, params: dict[str, Any]) -> None:
        assert self.call_count == 1, f"Expected 1 call, got {self.call_count}: {self.calls}"
        assert self.calls[0] == (section, method, params), (
            f"Expected call ({section!r}, {method!r}, {params!r}), got {self.calls[0]}"
        )

    def assert_not_called(self) -> None:
        assert self.call_count == 0, f"Expected no calls, got {self.call_count}: {self.calls}"


def _parse(argv: list[str]) -> argparse.Namespace:
    """Parse argv through the full CLI parser and return the Namespace."""
    return build_parser().parse_args(argv)


# ---------------------------------------------------------------------------
# 1. is_destructive — classification
# ---------------------------------------------------------------------------


class TestIsDestructive:
    """Verify that read-only methods are classified as read, destructive as destructive."""

    # --- READ-ONLY methods ---

    def test_index_is_read(self) -> None:
        assert is_destructive("index") is False

    def test_getBalance_is_read(self) -> None:
        assert is_destructive("getBalance") is False

    def test_getOrderList_is_read(self) -> None:
        assert is_destructive("getOrderList") is False

    def test_databaseGetList_is_read(self) -> None:
        """Leading token is 'database' (not a read verb), but 'get' follows — should be read."""
        # Note: _tokens("databaseGetList") → ["database", "get", "list"]
        # first token is "database", not in _READ_VERBS; but "get" is in _READ_VERBS,
        # not in _DESTRUCTIVE_VERBS. No destructive verbs → defaults to read-only.
        assert is_destructive("databaseGetList") is False

    def test_getPayRecommendations_is_read(self) -> None:
        assert is_destructive("getPayRecommendations") is False

    def test_isRunning_is_read(self) -> None:
        assert is_destructive("isRunning") is False

    def test_load_is_read(self) -> None:
        assert is_destructive("load") is False

    def test_download_is_read(self) -> None:
        assert is_destructive("download") is False

    # --- DESTRUCTIVE methods ---

    def test_createMbox_is_destructive(self) -> None:
        assert is_destructive("createMbox") is True

    def test_databaseMysqlCreate_is_destructive(self) -> None:
        assert is_destructive("databaseMysqlCreate") is True

    def test_databaseMysqlDelete_is_destructive(self) -> None:
        assert is_destructive("databaseMysqlDelete") is True

    def test_changeAutoreply_is_destructive(self) -> None:
        assert is_destructive("changeAutoreply") is True

    def test_buy_is_destructive(self) -> None:
        assert is_destructive("buy") is True

    def test_copy_is_destructive(self) -> None:
        assert is_destructive("copy") is True

    def test_installLetsEncrypt_is_destructive(self) -> None:
        assert is_destructive("installLetsEncrypt") is True

    def test_makeAccountCopy_is_destructive(self) -> None:
        assert is_destructive("makeAccountCopy") is True

    def test_addTask_is_destructive(self) -> None:
        assert is_destructive("addTask") is True

    def test_removeTask_is_destructive(self) -> None:
        assert is_destructive("removeTask") is True


# ---------------------------------------------------------------------------
# 2. Parser wiring — args.func is callable after parsing
# ---------------------------------------------------------------------------


class TestParserWiring:
    """Verify each section alias registers subcommands and func is set correctly."""

    def test_pay_getBalance_has_callable_func(self) -> None:
        args = _parse(["pay", "getBalance"])
        assert callable(args.func), "args.func must be callable after parsing 'pay getBalance'"

    def test_mail_getDomainsList_has_callable_func(self) -> None:
        args = _parse(["mail", "getDomainsList"])
        assert callable(args.func)

    def test_db_databaseGetList_has_callable_func(self) -> None:
        args = _parse(["db", "databaseGetList"])
        assert callable(args.func)

    def test_ssl_index_has_callable_func(self) -> None:
        args = _parse(["ssl", "index"])
        assert callable(args.func)

    def test_all_section_aliases_registered(self) -> None:
        """Every alias in SECTION_ALIASES must be a recognized top-level command."""
        parser = build_parser()
        for alias in SECTION_ALIASES:
            # Parsing just the alias should set func (to the _no_method fallback)
            # — it must not raise SystemExit(2) for "unrecognized arguments"
            args = parser.parse_args([alias, "--help"] if False else [alias])
            # func is set to _no_method fallback; the key thing is no parse error
            assert hasattr(args, "func"), f"alias '{alias}' did not wire up args.func"


# ---------------------------------------------------------------------------
# 3. Read method dispatches to client.call with correct section/method/params
# ---------------------------------------------------------------------------


class TestReadMethodDispatch:
    """Verify that a read handler calls client.call with the right args."""

    def test_mail_getMailboxesList_with_domain(self) -> None:
        """Parsing 'mail getMailboxesList --domain example.ru' passes domain param."""
        client = FakeClient(return_value=[{"mbox": "user@example.ru"}])
        args = _parse(["mail", "getMailboxesList", "--domain", "example.ru"])
        result = args.func(client, args)
        client.assert_called_once_with("vh/mail", "getMailboxesList", {"domain": "example.ru"})
        assert result == [{"mbox": "user@example.ru"}]

    def test_pay_getBalance_no_params(self) -> None:
        """Parsing 'pay getBalance' calls client with empty params."""
        sentinel = {"balance": 100.0}
        client = FakeClient(return_value=sentinel)
        args = _parse(["pay", "getBalance"])
        result = args.func(client, args)
        client.assert_called_once_with("pay", "getBalance", {})
        assert result is sentinel

    def test_ssl_index_no_params(self) -> None:
        """Parsing 'ssl index' calls client with empty params dict."""
        client = FakeClient(return_value=[])
        args = _parse(["ssl", "index"])
        args.func(client, args)
        client.assert_called_once_with("vh/ssl", "index", {})

    def test_db_databaseGetList_no_params(self) -> None:
        """Parsing 'db databaseGetList' calls client.call with correct section."""
        client = FakeClient(return_value=[])
        args = _parse(["db", "databaseGetList"])
        args.func(client, args)
        client.assert_called_once_with("vh/hosting", "databaseGetList", {})

    def test_params_json_merges_into_params(self) -> None:
        """--params-json is merged into params dict for a read method."""
        client = FakeClient(return_value=[])
        args = _parse(["ssl", "index", "--params-json", '{"page": 2, "perPage": 20}'])
        args.func(client, args)
        assert len(client.calls) == 1
        _, _, params = client.calls[0]
        assert params["page"] == 2
        assert params["perPage"] == 20

    def test_param_flag_merges_into_params(self) -> None:
        """--param key=value is parsed and merged into params."""
        client = FakeClient(return_value=[])
        args = _parse(["mail", "getDomainsList", "--param", "limit=5"])
        args.func(client, args)
        assert len(client.calls) == 1
        _, _, params = client.calls[0]
        # _coerce("5") -> 5 (int via json.loads)
        assert params["limit"] == 5

    def test_param_flag_json_coerce_int(self) -> None:
        """--param with numeric value is coerced to int, not str."""
        client = FakeClient(return_value=[])
        args = _parse(["mail", "getDomainsList", "--param", "limit=10"])
        args.func(client, args)
        _, _, params = client.calls[0]
        assert params["limit"] == 10
        assert isinstance(params["limit"], int)

    def test_multiple_flags_combined(self) -> None:
        """Named flag + --param both end up in the same params dict."""
        client = FakeClient(return_value=[])
        args = _parse([
            "mail", "getMailboxesList",
            "--domain", "example.ru",
            "--param", "limit=50",
        ])
        args.func(client, args)
        assert len(client.calls) == 1
        _, _, params = client.calls[0]
        assert params["domain"] == "example.ru"
        assert params["limit"] == 50


# ---------------------------------------------------------------------------
# 4. Destructive safety
# ---------------------------------------------------------------------------


class TestDestructiveSafety:
    """Verify the --yes / --dry-run / non-TTY safety contract for destructive methods."""

    def test_non_tty_no_yes_raises_config_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Non-interactive + no --yes must raise ConfigError without calling the client."""
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
        client = FakeClient()
        args = _parse([
            "mail", "createMbox",
            "--domain", "x.ru",
            "--mbox", "m",
            "--password", "p",
        ])
        with pytest.raises(ConfigError, match="non-interactive"):
            args.func(client, args)
        client.assert_not_called()

    def test_dry_run_returns_payload_no_client_call(self) -> None:
        """--dry-run must return a dry_run payload dict and NOT call client.call."""
        client = FakeClient()
        args = _parse([
            "mail", "createMbox",
            "--domain", "x.ru",
            "--mbox", "m",
            "--password", "p",
            "--dry-run",
        ])
        result = args.func(client, args)
        client.assert_not_called()
        assert result["dry_run"] is True
        assert result["section"] == "vh/mail"
        assert result["method"] == "createMbox"
        params = result["params"]
        assert params["domain"] == "x.ru"
        assert params["mbox"] == "m"
        assert params["password"] == "p"

    def test_yes_flag_calls_client(self) -> None:
        """--yes must bypass confirmation and invoke client.call."""
        sentinel = {"status": "created"}
        client = FakeClient(return_value=sentinel)
        args = _parse([
            "mail", "createMbox",
            "--domain", "x.ru",
            "--mbox", "m",
            "--password", "p",
            "--yes",
        ])
        result = args.func(client, args)
        assert len(client.calls) == 1
        section, method, params = client.calls[0]
        assert section == "vh/mail"
        assert method == "createMbox"
        assert params["domain"] == "x.ru"
        assert params["mbox"] == "m"
        assert params["password"] == "p"
        assert result is sentinel

    def test_databaseMysqlDelete_non_tty_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """db databaseMysqlDelete is destructive and must refuse in non-TTY without --yes."""
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
        client = FakeClient()
        args = _parse(["db", "databaseMysqlDelete", "--dbName", "mydb"])
        with pytest.raises(ConfigError, match="non-interactive"):
            args.func(client, args)
        client.assert_not_called()

    def test_databaseMysqlDelete_dry_run(self) -> None:
        """--dry-run on a db destructive method returns payload without calling client."""
        client = FakeClient()
        args = _parse([
            "db", "databaseMysqlDelete",
            "--dbName", "mydb",
            "--dry-run",
        ])
        result = args.func(client, args)
        client.assert_not_called()
        assert result["dry_run"] is True
        assert result["method"] == "databaseMysqlDelete"
        assert result["params"]["dbName"] == "mydb"

    def test_databaseMysqlCreate_yes_calls_client(self) -> None:
        """--yes on databaseMysqlCreate calls client.call with correct params."""
        client = FakeClient(return_value={"status": "ok"})
        args = _parse([
            "db", "databaseMysqlCreate",
            "--dbName", "newdb",
            "--dbPassword", "secret",
            "--yes",
        ])
        args.func(client, args)
        assert len(client.calls) == 1
        _, method, params = client.calls[0]
        assert method == "databaseMysqlCreate"
        assert params["dbName"] == "newdb"
        assert params["dbPassword"] == "secret"

    def test_installLetsEncrypt_dry_run(self) -> None:
        """installLetsEncrypt --dry-run must not call client."""
        client = FakeClient()
        args = _parse([
            "ssl", "installLetsEncrypt",
            "--domain", "example.ru",
            "--dry-run",
        ])
        result = args.func(client, args)
        client.assert_not_called()
        assert result["dry_run"] is True
        assert result["method"] == "installLetsEncrypt"

    def test_changeAutoreply_non_tty_no_yes_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """changeAutoreply is destructive — must refuse in non-TTY without --yes."""
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
        client = FakeClient()
        args = _parse([
            "mail", "changeAutoreply",
            "--domain", "x.ru",
            "--mbox", "user",
            "--text", "I am away",
        ])
        with pytest.raises(ConfigError, match="non-interactive"):
            args.func(client, args)
        client.assert_not_called()


# ---------------------------------------------------------------------------
# 5. _coerce and _dest_for unit tests
# ---------------------------------------------------------------------------


class TestCoerce:
    """Verify _coerce JSON-decodes where possible and keeps strings otherwise."""

    def test_integer_string(self) -> None:
        assert _coerce("10") == 10
        assert isinstance(_coerce("10"), int)

    def test_float_string(self) -> None:
        assert _coerce("3.14") == pytest.approx(3.14)

    def test_bool_true(self) -> None:
        assert _coerce("true") is True

    def test_bool_false(self) -> None:
        assert _coerce("false") is False

    def test_null(self) -> None:
        assert _coerce("null") is None

    def test_json_object(self) -> None:
        assert _coerce('{"a": 1}') == {"a": 1}

    def test_json_array(self) -> None:
        assert _coerce('[1, 2]') == [1, 2]

    def test_plain_string_kept(self) -> None:
        assert _coerce("example.ru") == "example.ru"

    def test_empty_string_kept(self) -> None:
        assert _coerce("") == ""

    def test_quoted_json_string(self) -> None:
        # JSON string "hello" -> Python string hello
        assert _coerce('"hello"') == "hello"


class TestDestFor:
    """Verify _dest_for produces stable, collision-free argparse dest names."""

    def test_simple_name(self) -> None:
        assert _dest_for("domain") == "p_domain"

    def test_camel_case_unchanged(self) -> None:
        # camelCase chars are alphanumeric — no substitution
        assert _dest_for("dbName") == "p_dbName"

    def test_hyphen_replaced(self) -> None:
        # hyphens are not alphanumeric
        assert _dest_for("my-param") == "p_my_param"

    def test_dot_replaced(self) -> None:
        assert _dest_for("foo.bar") == "p_foo_bar"

    def test_numeric_start(self) -> None:
        # numeric after prefix should be fine
        assert _dest_for("2fa") == "p_2fa"

    def test_underscore_kept(self) -> None:
        assert _dest_for("some_key") == "p_some_key"


class TestTokens:
    """Verify _tokens correctly splits camelCase into lowercase word tokens."""

    def test_simple_lower(self) -> None:
        assert _tokens("index") == ["index"]

    def test_camel_case(self) -> None:
        assert _tokens("getBalance") == ["get", "balance"]

    def test_multi_word(self) -> None:
        assert _tokens("getOrderList") == ["get", "order", "list"]

    def test_database_prefix(self) -> None:
        result = _tokens("databaseMysqlCreate")
        assert result[0] == "database"
        assert "create" in result

    def test_all_caps_abbreviation(self) -> None:
        # e.g. "editNS" → ["edit", "ns"] or similar — just verify no crash
        result = _tokens("editNS")
        assert isinstance(result, list)
        assert len(result) >= 1
