"""tests/test_raw_catalog.py — Unit tests for commands/raw.py (catalog validation).

All tests are offline: catalog lookups use the bundled catalog.json,
and client.call() is replaced by a fake that returns a sentinel.

Tests cover:
- Unknown method in known section raises ConfigError with available methods.
- Unknown section raises ConfigError with a hint.
- --no-validate bypasses catalog checks and calls the client regardless.
"""

from __future__ import annotations

import argparse
from typing import Any
from unittest.mock import MagicMock

import pytest

from sweb_cli.cli import build_parser
from sweb_cli.commands.raw import cmd_raw_call
from sweb_cli.errors import ConfigError

# Sentinel value returned by the fake client
_SENTINEL = object()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _args(**kwargs: Any) -> argparse.Namespace:
    """Build an argparse.Namespace with defaults needed by cmd_raw_call."""
    defaults = dict(
        section="domains",
        method="index",
        param=[],
        params_json=None,
        no_validate=False,
    )
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def _fake_client(return_value: Any = _SENTINEL) -> MagicMock:
    """Return a MagicMock whose .call() returns return_value."""
    c = MagicMock()
    c.call.return_value = return_value
    return c


def _parse(argv: list[str]) -> argparse.Namespace:
    """Parse argv through the full CLI parser and return the Namespace."""
    return build_parser().parse_args(argv)


# ---------------------------------------------------------------------------
# Unknown method in a known section -> ConfigError mentioning available methods
# ---------------------------------------------------------------------------


def test_unknown_method_raises_config_error() -> None:
    """cmd_raw_call() with a known section but unknown method raises ConfigError."""
    client = _fake_client()
    with pytest.raises(ConfigError) as exc_info:
        cmd_raw_call(client, _args(section="domains", method="nosuchmethod"))
    msg = str(exc_info.value)
    # Must mention the bad method name
    assert "nosuchmethod" in msg
    # Must hint at available methods
    assert "Available" in msg or "available" in msg


def test_unknown_method_via_parser() -> None:
    """Parsed 'call domains nosuchmethod' raises ConfigError (via args.func)."""
    args = _parse(["call", "domains", "nosuchmethod"])
    client = _fake_client()
    with pytest.raises(ConfigError):
        args.func(client, args)


# ---------------------------------------------------------------------------
# Unknown section -> ConfigError with "Did you mean" or "sweb sections" hint
# ---------------------------------------------------------------------------


def test_unknown_section_raises_config_error() -> None:
    """cmd_raw_call() with an unknown section raises ConfigError."""
    client = _fake_client()
    with pytest.raises(ConfigError) as exc_info:
        cmd_raw_call(client, _args(section="nope_xyz", method="index"))
    msg = str(exc_info.value)
    assert "nope_xyz" in msg


def test_unknown_section_hint_in_error() -> None:
    """ConfigError for an unknown section should include a hint."""
    client = _fake_client()
    with pytest.raises(ConfigError) as exc_info:
        cmd_raw_call(client, _args(section="nopenothere", method="index"))
    msg = str(exc_info.value)
    # The hint is either "Did you mean" or "Run 'sweb sections'"
    has_hint = "Did you mean" in msg or "sweb sections" in msg
    assert has_hint, f"Expected a hint in error message, got: {msg!r}"


def test_unknown_section_via_parser() -> None:
    """Parsed 'call nope index' raises ConfigError."""
    args = _parse(["call", "nope", "index"])
    client = _fake_client()
    with pytest.raises(ConfigError):
        args.func(client, args)


# ---------------------------------------------------------------------------
# --no-validate bypasses catalog checks
# ---------------------------------------------------------------------------


def test_no_validate_bypasses_section_check() -> None:
    """--no-validate: unknown section does NOT raise; client.call() is invoked."""
    client = _fake_client()
    result = cmd_raw_call(
        client,
        _args(section="nope_xyz", method="index", no_validate=True),
    )
    client.call.assert_called_once()
    assert result is _SENTINEL


def test_no_validate_bypasses_method_check() -> None:
    """--no-validate: unknown method in a known section does NOT raise."""
    client = _fake_client()
    result = cmd_raw_call(
        client,
        _args(section="domains", method="nosuchmethod", no_validate=True),
    )
    client.call.assert_called_once()
    assert result is _SENTINEL


def test_no_validate_via_parser() -> None:
    """Parsed 'call domains nosuchmethod --no-validate' bypasses validation."""
    args = _parse(["call", "domains", "nosuchmethod", "--no-validate"])
    client = _fake_client()
    # Should not raise
    result = args.func(client, args)
    client.call.assert_called_once()
    assert result is _SENTINEL


# ---------------------------------------------------------------------------
# Happy path: known section + method calls client
# ---------------------------------------------------------------------------


def test_known_section_and_method_calls_client() -> None:
    """cmd_raw_call() with a valid section/method calls client.call and returns result."""
    client = _fake_client(["domain.test"])
    result = cmd_raw_call(
        client,
        _args(section="domains", method="index"),
    )
    client.call.assert_called_once_with("domains", "index", {})
    assert result == ["domain.test"]


# ---------------------------------------------------------------------------
# --param parsing
# ---------------------------------------------------------------------------


def test_param_kv_parsed() -> None:
    """--param key=value pairs are parsed into the call params dict."""
    client = _fake_client({"ok": True})
    cmd_raw_call(
        client,
        _args(
            section="domains",
            method="index",
            param=["id=42"],
            no_validate=False,
        ),
    )
    # id=42 — value should be coerced to int by parse_params
    _section, _method, params = client.call.call_args[0]
    assert "id" in params
    assert params["id"] == 42


# ---------------------------------------------------------------------------
# --params-json bad JSON raises ConfigError
# ---------------------------------------------------------------------------


def test_params_json_invalid_raises() -> None:
    """--params-json with invalid JSON raises ConfigError."""
    client = _fake_client()
    with pytest.raises(ConfigError, match="not valid JSON"):
        cmd_raw_call(
            client,
            _args(
                section="domains",
                method="index",
                params_json="NOT_JSON",
                no_validate=True,  # skip catalog, focus on json parse
            ),
        )


def test_params_json_non_dict_raises() -> None:
    """--params-json with a JSON array (not object) raises ConfigError."""
    client = _fake_client()
    with pytest.raises(ConfigError, match="must be a JSON object"):
        cmd_raw_call(
            client,
            _args(
                section="domains",
                method="index",
                params_json="[1, 2, 3]",
                no_validate=True,
            ),
        )
