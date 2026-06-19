"""tests/test_dns.py — Unit tests for commands/dns.py.

All tests are offline — network calls are either avoided via --dry-run
or captured by a fake client that records calls and returns canned data.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any
from unittest.mock import MagicMock

import pytest

from sweb_cli.cli import build_parser
from sweb_cli.commands.dns import (
    cmd_dns_export,
    cmd_dns_list,
    cmd_dns_set_main,
    cmd_dns_set_mx,
    cmd_dns_set_ns,
    cmd_dns_set_srv,
    cmd_dns_set_txt,
)
from sweb_cli.errors import ConfigError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _args(**kwargs: Any) -> argparse.Namespace:
    """Build an argparse.Namespace with defaults for shared write-safety args."""
    defaults = dict(yes=False, dry_run=False)
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def _fake_client(return_value: Any = None) -> MagicMock:
    """Return a MagicMock whose .call() records invocations and returns return_value."""
    c = MagicMock()
    c.call.return_value = return_value
    return c


def _parse(argv: list[str]) -> argparse.Namespace:
    """Parse argv through the full CLI parser and return the Namespace."""
    return build_parser().parse_args(argv)


# ---------------------------------------------------------------------------
# dns list — calls client.call("domains/dns", "info", {"domain": ...})
# ---------------------------------------------------------------------------


def test_dns_list_calls_info() -> None:
    """cmd_dns_list() must call client.call('domains/dns', 'info', {'domain': ...})."""
    canned = [{"type": "A", "value": "1.2.3.4"}]
    client = _fake_client(canned)
    result = cmd_dns_list(client, _args(domain="example.com"))
    client.call.assert_called_once_with("domains/dns", "info", {"domain": "example.com"})
    assert result == canned


def test_dns_list_via_parser() -> None:
    """Parsed 'dns list example.com' dispatches to cmd_dns_list."""
    canned = [{"type": "MX"}]
    client = _fake_client(canned)
    args = _parse(["dns", "list", "example.com"])
    result = args.func(client, args)
    client.call.assert_called_once_with("domains/dns", "info", {"domain": "example.com"})
    assert result == canned


# ---------------------------------------------------------------------------
# dns export
# ---------------------------------------------------------------------------


def test_dns_export_calls_get_file() -> None:
    """cmd_dns_export() must call client.call('domains/dns', 'getFile', {'domain': ...})."""
    canned = {"mimetype": "text/plain", "content": "$ORIGIN example.com.", "name": "zone.txt"}
    client = _fake_client(canned)
    result = cmd_dns_export(client, _args(domain="example.com"))
    client.call.assert_called_once_with("domains/dns", "getFile", {"domain": "example.com"})
    assert result == canned


# ---------------------------------------------------------------------------
# --dry-run for all set-* commands
# ---------------------------------------------------------------------------


def test_set_mx_dry_run() -> None:
    """cmd_dns_set_mx() with --dry-run returns dry_run dict without calling the API."""
    args = _args(
        domain="example.com",
        action="add",
        index=0,
        priority=10,
        value="mail.example.com",
        subdomain=None,
        dry_run=True,
        yes=False,
    )
    client = _fake_client()
    result = cmd_dns_set_mx(client, args)
    assert result["dry_run"] is True
    assert result["method"] == "editMx"
    client.call.assert_not_called()


def test_set_txt_dry_run() -> None:
    """cmd_dns_set_txt() with --dry-run returns dry_run dict without calling the API."""
    args = _args(
        domain="example.com",
        action="add",
        index=0,
        value="v=spf1 include:example.com ~all",
        subdomain=None,
        dry_run=True,
        yes=False,
    )
    client = _fake_client()
    result = cmd_dns_set_txt(client, args)
    assert result["dry_run"] is True
    assert result["method"] == "editTxt"
    client.call.assert_not_called()


def test_set_ns_dry_run() -> None:
    """cmd_dns_set_ns() with --dry-run returns dry_run dict."""
    args = _args(
        domain="example.com",
        action="edit",
        index=0,
        value="ns1.example.com",
        subdomain=None,
        dry_run=True,
        yes=False,
    )
    client = _fake_client()
    result = cmd_dns_set_ns(client, args)
    assert result["dry_run"] is True
    assert result["method"] == "editNS"
    client.call.assert_not_called()


def test_set_main_dry_run() -> None:
    """cmd_dns_set_main() with --dry-run returns dry_run dict, includes all params."""
    args = _args(
        domain="example.com",
        action="edit",
        index=0,
        type="A",
        value="1.2.3.4",
        name=None,
        prefix=None,
        dry_run=True,
        yes=False,
    )
    client = _fake_client()
    result = cmd_dns_set_main(client, args)
    assert result["dry_run"] is True
    assert result["method"] == "editMain"
    assert result["params"]["domain"] == "example.com"
    client.call.assert_not_called()


def test_set_srv_dry_run() -> None:
    """cmd_dns_set_srv() with --dry-run returns dry_run dict."""
    args = _args(
        domain="example.com",
        action="add",
        index=0,
        priority=10,
        ttl=300,
        weight=1,
        target="sip.example.com",
        service="_sip",
        protocol="_tcp",
        port=5060,
        subdomain=None,
        dry_run=True,
        yes=False,
    )
    client = _fake_client()
    result = cmd_dns_set_srv(client, args)
    assert result["dry_run"] is True
    assert result["method"] == "editSrv"
    client.call.assert_not_called()


# ---------------------------------------------------------------------------
# Non-TTY without --yes must raise ConfigError
# ---------------------------------------------------------------------------


def test_set_mx_non_tty_no_yes_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """set-mx without --yes in non-interactive (non-TTY) mode must raise ConfigError."""
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    args = _args(
        domain="example.com",
        action="add",
        index=0,
        priority=10,
        value="mail.example.com",
        subdomain=None,
        dry_run=False,
        yes=False,
    )
    client = _fake_client()
    with pytest.raises(ConfigError, match="non-interactive"):
        cmd_dns_set_mx(client, args)


def test_set_main_non_tty_no_yes_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """set-main without --yes in non-interactive mode must raise ConfigError."""
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    args = _args(
        domain="example.com",
        action="add",
        index=0,
        type="A",
        value="1.2.3.4",
        name=None,
        prefix=None,
        dry_run=False,
        yes=False,
    )
    client = _fake_client()
    with pytest.raises(ConfigError, match="non-interactive"):
        cmd_dns_set_main(client, args)


# ---------------------------------------------------------------------------
# --yes flag: should call client directly (no prompt)
# ---------------------------------------------------------------------------


def test_set_main_yes_calls_client() -> None:
    """cmd_dns_set_main() with --yes must call client.call() immediately."""
    canned = {"status": "ok"}
    client = _fake_client(canned)
    args = _args(
        domain="example.com",
        action="edit",
        index=0,
        type="A",
        value="5.6.7.8",
        name=None,
        prefix=None,
        dry_run=False,
        yes=True,
    )
    result = cmd_dns_set_main(client, args)
    assert client.call.called
    assert result == canned


# ---------------------------------------------------------------------------
# via parser: dry-run flag is parsed correctly
# ---------------------------------------------------------------------------


def test_set_main_via_parser_dry_run() -> None:
    """Parsed 'dns set-main example.com --type A --value 1.2.3.4 --dry-run' works."""
    args = _parse([
        "dns", "set-main", "example.com",
        "--type", "A", "--value", "1.2.3.4", "--dry-run",
    ])
    client = _fake_client()
    result = args.func(client, args)
    assert result["dry_run"] is True
    client.call.assert_not_called()
