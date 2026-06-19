"""
commands/discover.py — Offline API-discovery subcommands backed by the bundled catalog.

Exposes:
    register(subparsers, client_factory=None)  — wire up 'sections', 'methods', 'describe'
    cmd_sections(client, args)                 — sweb sections
    cmd_methods(client, args)                  — sweb methods <section>
    cmd_describe(client, args)                 — sweb describe <section> <method>

All handlers are fully offline — they do not use the network and ignore ``client``.
"""

from __future__ import annotations

import argparse
from typing import Any

from sweb_cli.errors import ConfigError
from sweb_cli import catalog


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def cmd_sections(client: Any, args: argparse.Namespace) -> list[dict[str, Any]]:
    """
    Return a compact summary of every section in the bundled API catalog.

    Each entry contains: section, titles, description, n_methods.

    Args:
        client: Ignored — this command is fully offline.
        args:   Namespace (no relevant attributes).
    """
    return catalog.list_sections()


def cmd_methods(client: Any, args: argparse.Namespace) -> list[dict[str, Any]]:
    """
    Return the list of methods for a given API section.

    Each entry contains: name, description.

    Args:
        client:       Ignored — this command is fully offline.
        args.section: API section name (e.g. "domains", "domains/dns").

    Raises:
        ConfigError: If the section is not found in the catalog.
    """
    section_name: str = args.section
    sec = catalog.get_section(section_name)

    if sec is None:
        suggestions = catalog.suggest_sections(section_name)
        if suggestions:
            hint = f"Did you mean: {suggestions}?"
        else:
            hint = f"Known sections include: {catalog.section_names()[:8]}"
        raise ConfigError(f"Unknown section: {section_name}. {hint}")

    return [
        {"name": m["name"], "description": m.get("description", "")}
        for m in sec.get("methods", [])
    ]


def cmd_describe(client: Any, args: argparse.Namespace) -> dict[str, Any]:
    """
    Return the full method descriptor for a given section/method pair.

    Args:
        client:       Ignored — this command is fully offline.
        args.section: API section name (e.g. "domains").
        args.method:  Method name within that section (e.g. "index").

    Raises:
        ConfigError: If the section is unknown, or the method is not found in
                     the section.
    """
    section_name: str = args.section
    method_name: str = args.method

    # Validate section first so we can give a targeted hint.
    sec = catalog.get_section(section_name)
    if sec is None:
        suggestions = catalog.suggest_sections(section_name)
        if suggestions:
            hint = f"Did you mean: {suggestions}?"
        else:
            hint = f"Known sections include: {catalog.section_names()[:8]}"
        raise ConfigError(f"Unknown section: {section_name}. {hint}")

    result = catalog.get_method(section_name, method_name)
    if result is None:
        available = catalog.method_names(section_name)
        raise ConfigError(
            f"Unknown method '{method_name}' in section '{section_name}'. "
            f"Available: {available}"
        )

    return result


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register(subparsers: argparse._SubParsersAction, client_factory: Any = None) -> None:  # type: ignore[type-arg]
    """
    Register offline API-discovery subparsers: 'sections', 'methods', 'describe'.

    client_factory: unused — all discovery commands are offline.

    Usage:
        sweb sections
        sweb methods <section>
        sweb describe <section> <method>

    Examples:
        sweb sections
        sweb methods domains
        sweb describe domains index
        sweb describe domains/dns info
    """
    # ------------------------------------------------------------------
    # sweb sections
    # ------------------------------------------------------------------
    sections_parser = subparsers.add_parser(
        "sections",
        help="List all sections in the bundled API catalog (offline)",
        description=(
            "List every API section in the bundled SpaceWeb catalog. "
            "Returns section name, titles, description, and method count. "
            "No network access required."
        ),
    )

    def _handle_sections(client: Any, args: argparse.Namespace) -> Any:
        return cmd_sections(client, args)

    sections_parser.set_defaults(func=_handle_sections)

    # ------------------------------------------------------------------
    # sweb methods <section>
    # ------------------------------------------------------------------
    methods_parser = subparsers.add_parser(
        "methods",
        help="List methods for a catalog section (offline)",
        description=(
            "List every method available under a given API section according to "
            "the bundled catalog. Returns method name and description. "
            "No network access required."
        ),
        epilog=(
            "Examples:\n"
            "  sweb methods domains\n"
            "  sweb methods domains/dns\n"
            "  sweb methods pay\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    methods_parser.add_argument(
        "section",
        help="API section name (e.g. domains, domains/dns, pay, vps)",
    )

    def _handle_methods(client: Any, args: argparse.Namespace) -> Any:
        return cmd_methods(client, args)

    methods_parser.set_defaults(func=_handle_methods)

    # ------------------------------------------------------------------
    # sweb describe <section> <method>
    # ------------------------------------------------------------------
    describe_parser = subparsers.add_parser(
        "describe",
        help="Show full descriptor for a catalog method (offline)",
        description=(
            "Return the full method descriptor from the bundled catalog: "
            "name, description, parameter list, response type, and example request. "
            "No network access required."
        ),
        epilog=(
            "Examples:\n"
            "  sweb describe domains index\n"
            "  sweb describe domains/dns info\n"
            "  sweb describe pay index\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    describe_parser.add_argument(
        "section",
        help="API section name (e.g. domains, domains/dns, pay)",
    )
    describe_parser.add_argument(
        "method",
        help="Method name within the section (e.g. index, info, move)",
    )

    def _handle_describe(client: Any, args: argparse.Namespace) -> Any:
        return cmd_describe(client, args)

    describe_parser.set_defaults(func=_handle_describe)
