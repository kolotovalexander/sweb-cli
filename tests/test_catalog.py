"""tests/test_catalog.py — Unit tests for catalog.py (offline, catalog.json backed).

All assertions rely on the bundled catalog.json shipped with the package.
No network calls are made.
"""

from __future__ import annotations


from sweb_cli.catalog import (
    get_method,
    get_section,
    list_sections,
    load_catalog,
    suggest_sections,
)


# ---------------------------------------------------------------------------
# load_catalog / list_sections
# ---------------------------------------------------------------------------


def test_load_catalog_returns_sections() -> None:
    """load_catalog() must return a dict with a non-empty 'sections' list."""
    cat = load_catalog()
    assert "sections" in cat
    assert isinstance(cat["sections"], list)


def test_list_sections_returns_at_least_20() -> None:
    """list_sections() must return >= 20 entries (catalog is non-trivial)."""
    sections = list_sections()
    assert len(sections) >= 20, f"Expected >= 20 sections, got {len(sections)}"


def test_list_sections_entry_shape() -> None:
    """Each entry from list_sections() must have section, titles, description, n_methods."""
    sections = list_sections()
    assert sections  # non-empty
    entry = sections[0]
    for key in ("section", "titles", "description", "n_methods"):
        assert key in entry, f"Key '{key}' missing from list_sections() entry"


# ---------------------------------------------------------------------------
# get_section — exact and case-insensitive
# ---------------------------------------------------------------------------


def test_get_section_exact_match() -> None:
    """get_section('domains/dns') must return a non-None dict."""
    sec = get_section("domains/dns")
    assert sec is not None
    assert sec["section"] == "domains/dns"


def test_get_section_case_insensitive() -> None:
    """get_section('DOMAINS/DNS') must work the same as 'domains/dns'."""
    sec_lower = get_section("domains/dns")
    sec_upper = get_section("DOMAINS/DNS")
    assert sec_upper is not None
    assert sec_lower is not None
    assert sec_upper["section"] == sec_lower["section"]


def test_get_section_missing_returns_none() -> None:
    """get_section('nope') must return None for an unknown section."""
    assert get_section("nope") is None


def test_get_section_mixed_case() -> None:
    """get_section() must be case-insensitive for any mixed-case input."""
    sec = get_section("Domains/Dns")
    assert sec is not None


# ---------------------------------------------------------------------------
# get_method
# ---------------------------------------------------------------------------


def test_get_method_returns_dict_with_params() -> None:
    """get_method('domains/dns', 'editMain') must return a dict with a 'params' list."""
    m = get_method("domains/dns", "editMain")
    assert m is not None
    assert isinstance(m, dict)
    assert "params" in m
    assert isinstance(m["params"], list)
    assert len(m["params"]) > 0


def test_get_method_unknown_section_returns_none() -> None:
    """get_method() must return None when the section is unknown."""
    assert get_method("nosuchsection", "index") is None


def test_get_method_unknown_method_returns_none() -> None:
    """get_method() must return None when the method is unknown within a real section."""
    assert get_method("domains/dns", "nosuchmethod") is None


# ---------------------------------------------------------------------------
# suggest_sections
# ---------------------------------------------------------------------------


def test_suggest_sections_finds_domains_subsections() -> None:
    """suggest_sections('domain') must include at least one 'domains*' entry."""
    suggestions = suggest_sections("domain")
    assert any("domain" in s for s in suggestions), (
        f"Expected a 'domain*' section in suggestions, got {suggestions}"
    )


def test_suggest_sections_empty_for_garbage() -> None:
    """suggest_sections on nonsense must return [] or an empty list."""
    result = suggest_sections("zzzznotasection_xyz_999")
    assert isinstance(result, list)
    assert result == []


def test_suggest_sections_limit() -> None:
    """suggest_sections must not return more than the limit (default 8)."""
    result = suggest_sections("v")  # 'v' will match many vps/vh sections
    assert len(result) <= 8
