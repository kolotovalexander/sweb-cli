"""tests/test_discover.py — Unit tests for commands/discover.py.

All handlers are fully offline (no network, no real client needed).
Tests call handlers directly via args.func(None, args) or the handler functions.
"""

from __future__ import annotations

import argparse
from typing import Any

import pytest

from sweb_cli.cli import build_parser
from sweb_cli.commands.discover import cmd_describe, cmd_methods, cmd_sections
from sweb_cli.errors import ConfigError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _args(**kwargs: Any) -> argparse.Namespace:
    """Build a minimal argparse.Namespace for handler tests."""
    return argparse.Namespace(**kwargs)


def _parse(argv: list[str]) -> argparse.Namespace:
    """Parse argv through the full CLI parser and return the Namespace."""
    parser = build_parser()
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------
# cmd_sections
# ---------------------------------------------------------------------------


def test_cmd_sections_returns_list() -> None:
    """cmd_sections() must return a non-empty list."""
    result = cmd_sections(None, _args())
    assert isinstance(result, list)
    assert len(result) >= 20


def test_cmd_sections_entry_has_required_keys() -> None:
    """Each section entry must have section, titles, description, n_methods."""
    result = cmd_sections(None, _args())
    entry = result[0]
    for key in ("section", "titles", "description", "n_methods"):
        assert key in entry, f"Key '{key}' missing from sections entry"


def test_sections_via_parser() -> None:
    """Parsed 'sections' args.func dispatches to cmd_sections and returns a list."""
    args = _parse(["sections"])
    result = args.func(None, args)
    assert isinstance(result, list)
    assert len(result) >= 20


# ---------------------------------------------------------------------------
# cmd_methods
# ---------------------------------------------------------------------------


def test_cmd_methods_known_section() -> None:
    """cmd_methods() with a known section returns a non-empty list of name/description dicts."""
    result = cmd_methods(None, _args(section="domains/dns"))
    assert isinstance(result, list)
    assert len(result) > 0
    assert all("name" in m for m in result)
    names = [m["name"] for m in result]
    assert "info" in names


def test_cmd_methods_unknown_section_raises() -> None:
    """cmd_methods() with an unknown section must raise ConfigError."""
    with pytest.raises(ConfigError):
        cmd_methods(None, _args(section="totallyfakesection_xyz"))


def test_methods_via_parser() -> None:
    """Parsed 'methods domains/dns' dispatches correctly and returns expected names."""
    args = _parse(["methods", "domains/dns"])
    result = args.func(None, args)
    names = [m["name"] for m in result]
    assert "info" in names
    assert "editMain" in names


def test_methods_via_parser_unknown_section_raises() -> None:
    """Parsed 'methods nothere' must raise ConfigError."""
    args = _parse(["methods", "nothere"])
    with pytest.raises(ConfigError):
        args.func(None, args)


# ---------------------------------------------------------------------------
# cmd_describe
# ---------------------------------------------------------------------------


def test_cmd_describe_known_method() -> None:
    """cmd_describe() returns a full method dict for a known section/method."""
    result = cmd_describe(None, _args(section="domains/dns", method="editMain"))
    assert isinstance(result, dict)
    assert result["name"] == "editMain"
    assert "params" in result
    assert len(result["params"]) > 0


def test_cmd_describe_unknown_section_raises() -> None:
    """cmd_describe() raises ConfigError when section is not found."""
    with pytest.raises(ConfigError, match="Unknown section"):
        cmd_describe(None, _args(section="nosection_xyz", method="index"))


def test_cmd_describe_unknown_method_raises() -> None:
    """cmd_describe() raises ConfigError when method is not found in a real section."""
    with pytest.raises(ConfigError, match="Unknown method"):
        cmd_describe(None, _args(section="domains/dns", method="nosuchmethod_xyz"))


def test_describe_via_parser() -> None:
    """Parsed 'describe domains/dns editMain' dispatches and returns correct method."""
    args = _parse(["describe", "domains/dns", "editMain"])
    result = args.func(None, args)
    assert result["name"] == "editMain"
    param_names = {p["name"] for p in result["params"]}
    assert "domain" in param_names


def test_describe_via_parser_bad_section_raises() -> None:
    """Parsed 'describe nope index' must raise ConfigError."""
    args = _parse(["describe", "nope", "index"])
    with pytest.raises(ConfigError):
        args.func(None, args)


def test_describe_via_parser_bad_method_raises() -> None:
    """Parsed 'describe domains/dns badmethod' must raise ConfigError."""
    args = _parse(["describe", "domains/dns", "badmethod"])
    with pytest.raises(ConfigError):
        args.func(None, args)
