"""tests/test_catalog_parser.py — Unit tests for catalog_parser.py.

All tests are offline (pure text parsing, no network).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sweb_cli.catalog_parser import parse_section

# ---------------------------------------------------------------------------
# Fixture paths
# ---------------------------------------------------------------------------

_FIXTURES = Path(__file__).parent / "fixtures" / "catalog_raw"
_DNS_FIXTURE = _FIXTURES / "domains_dns.txt"
_DOMAINS_FIXTURE = _FIXTURES / "domains.txt"


# ---------------------------------------------------------------------------
# domains/dns fixture tests
# ---------------------------------------------------------------------------


def test_parse_dns_section_name() -> None:
    """parse_section() on domains_dns.txt must return section == 'domains/dns'."""
    text = _DNS_FIXTURE.read_text(encoding="utf-8")
    result = parse_section(text)
    assert result["section"] == "domains/dns"


def test_parse_dns_path_endswith() -> None:
    """path must end with '/domains/dns'."""
    text = _DNS_FIXTURE.read_text(encoding="utf-8")
    result = parse_section(text)
    assert result["path"].endswith("/domains/dns")


def test_parse_dns_auth_required() -> None:
    """domains/dns page requires authorisation."""
    text = _DNS_FIXTURE.read_text(encoding="utf-8")
    result = parse_section(text)
    assert result["auth"] is True


def test_parse_dns_method_names() -> None:
    """Must find info, editMx, editMain, getFile in the method list."""
    text = _DNS_FIXTURE.read_text(encoding="utf-8")
    result = parse_section(text)
    names = [m["name"] for m in result["methods"]]
    for expected in ("info", "editMx", "editMain", "getFile"):
        assert expected in names, f"Method '{expected}' not found; got {names}"


def test_parse_dns_edit_main_params() -> None:
    """editMain must have params covering domain/action/index/name/type/value/prefix."""
    text = _DNS_FIXTURE.read_text(encoding="utf-8")
    result = parse_section(text)
    methods_by_name = {m["name"]: m for m in result["methods"]}
    assert "editMain" in methods_by_name, "editMain missing from parsed methods"
    param_names = {p["name"] for p in methods_by_name["editMain"]["params"]}
    for expected in ("domain", "action", "index", "name", "type", "value", "prefix"):
        assert expected in param_names, (
            f"Param '{expected}' missing from editMain; got {param_names}"
        )


# ---------------------------------------------------------------------------
# domains.txt fixture tests (>10 methods)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not _DOMAINS_FIXTURE.exists(),
    reason="domains.txt fixture not present",
)
def test_parse_domains_has_many_methods() -> None:
    """domains.txt must parse to >10 methods (rich section)."""
    text = _DOMAINS_FIXTURE.read_text(encoding="utf-8")
    result = parse_section(text)
    assert len(result["methods"]) > 10, (
        f"Expected >10 methods, got {len(result['methods'])}"
    )


@pytest.mark.skipif(
    not _DOMAINS_FIXTURE.exists(),
    reason="domains.txt fixture not present",
)
def test_parse_domains_section_field() -> None:
    """domains.txt section field must equal 'domains'."""
    text = _DOMAINS_FIXTURE.read_text(encoding="utf-8")
    result = parse_section(text)
    assert result["section"] == "domains"


# ---------------------------------------------------------------------------
# Error case
# ---------------------------------------------------------------------------


def test_parse_section_raises_on_missing_path() -> None:
    """parse_section() must raise ValueError when there is no object path."""
    with pytest.raises(ValueError, match="no object path found"):
        parse_section("Hello\nWorld\n")
