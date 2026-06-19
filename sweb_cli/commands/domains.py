"""
commands/domains.py — Domain management subcommands.

Exposes:
    register(subparsers, client_factory)  — wire up 'domains' parser tree
    cmd_domains_list(client, args)        — sweb domains list
    cmd_domains_info(client, args)        — sweb domains info <domain>
    cmd_domains_move(client, args)        — sweb domains move <domain>
    cmd_domains_dns(client, args)         — sweb domains dns <domain> [<method>] [--param k=v ...]
    parse_params(param_list)              — shared --param parser (also imported by raw.py)
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from sweb_cli.errors import ApiError, ConfigError


# ---------------------------------------------------------------------------
# Shared utility: --param parsing
# ---------------------------------------------------------------------------


def parse_params(param_list: list[str]) -> dict[str, Any]:
    """
    Parse a list of "key=value" strings into a dict.

    Value coercion order:
      1. Try json.loads(value) — preserves int, float, bool, null, object, array.
      2. Fallback: raw string.

    Raises ConfigError on malformed entries (no '=' separator).
    """
    result: dict[str, Any] = {}
    for item in param_list:
        if "=" not in item:
            raise ConfigError(
                f"Invalid --param format {item!r}: expected 'key=value'."
            )
        key, _, raw_value = item.partition("=")
        try:
            value: Any = json.loads(raw_value)
        except (json.JSONDecodeError, ValueError):
            value = raw_value
        result[key] = value
    return result


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def cmd_domains_list(client: Any, args: argparse.Namespace) -> Any:
    """
    List all domains on the account.

    Calls domains/index with empty params and returns the full result.
    """
    return client.call("domains", "index", {})


def cmd_domains_info(client: Any, args: argparse.Namespace) -> Any:
    """
    Return the single entry for args.domain from domains/index.

    Performs a case-insensitive match across the common domain-name fields the
    SpaceWeb API uses for a domain entry ('fqdn', 'fqdn_readable', 'domain',
    'name'). Raises ApiError(-1, "Domain not found: <name>") when no entry matches.
    """
    domain_name: str = args.domain
    entries: Any = client.call("domains", "index", {})

    # The API returns the domain under 'fqdn' (with 'fqdn_readable' for IDN);
    # match across the known identity fields to be robust to response shape.
    name_fields = ("fqdn", "fqdn_readable", "domain", "name")

    # Tolerate both list-of-dicts and dict responses (defensive).
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict):
                for field in name_fields:
                    value = entry.get(field)
                    if isinstance(value, str) and value.lower() == domain_name.lower():
                        return entry

    raise ApiError(-1, f"Domain not found: {domain_name}")


def cmd_domains_move(client: Any, args: argparse.Namespace) -> Any:
    """
    Initiate a domain transfer for args.domain.

    Calls domains/move and returns the result as-is.
    """
    return client.call("domains", "move", {"domain": args.domain})


def cmd_domains_dns(client: Any, args: argparse.Namespace) -> Any:
    """
    Best-effort passthrough to domains_dns/<method>.

    args.domain      — domain name, always included in params
    args.dns_method  — DNS method name (default: "index")
    args.param       — list of "key=value" strings

    NOTE: domains_dns methods are not publicly documented. This is a
    best-effort passthrough. Use 'sweb call domains_dns <method>' for
    full control over params.
    """
    params: dict[str, Any] = parse_params(args.param)
    params["domain"] = args.domain
    method: str = args.dns_method if args.dns_method else "index"
    return client.call("domains_dns", method, params)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register(subparsers: argparse._SubParsersAction, client_factory: Any) -> None:  # type: ignore[type-arg]
    """
    Register the 'domains' subparser and all its sub-subcommands.

    client_factory: callable() -> SwebClient — created lazily at dispatch time.
    """
    domains_parser = subparsers.add_parser(
        "domains",
        help="Domain management",
        description="Manage domains via the SpaceWeb API.",
    )
    domains_sub = domains_parser.add_subparsers(
        dest="domains_command",
        metavar="<subcommand>",
    )

    # ------------------------------------------------------------------
    # sweb domains list
    # ------------------------------------------------------------------
    list_parser = domains_sub.add_parser(
        "list",
        help="List all account domains",
        description="Return all domains registered on the SpaceWeb account.",
    )

    def _handle_list(client: Any, args: argparse.Namespace) -> Any:
        return cmd_domains_list(client, args)

    list_parser.set_defaults(func=_handle_list)

    # ------------------------------------------------------------------
    # sweb domains info <domain>
    # ------------------------------------------------------------------
    info_parser = domains_sub.add_parser(
        "info",
        help="Show details for a single domain",
        description="Fetch full domain listing and filter for the given domain name.",
    )
    info_parser.add_argument("domain", help="Domain name (e.g. example.com)")

    def _handle_info(client: Any, args: argparse.Namespace) -> Any:
        return cmd_domains_info(client, args)

    info_parser.set_defaults(func=_handle_info)

    # ------------------------------------------------------------------
    # sweb domains move <domain>
    # ------------------------------------------------------------------
    move_parser = domains_sub.add_parser(
        "move",
        help="Initiate domain transfer",
        description="Initiate an outgoing transfer (move) for the given domain.",
    )
    move_parser.add_argument("domain", help="Domain name to transfer (e.g. example.com)")

    def _handle_move(client: Any, args: argparse.Namespace) -> Any:
        return cmd_domains_move(client, args)

    move_parser.set_defaults(func=_handle_move)

    # ------------------------------------------------------------------
    # sweb domains dns <domain> [<method>] [--param k=v ...]
    # ------------------------------------------------------------------
    dns_parser = domains_sub.add_parser(
        "dns",
        help="DNS record management (best-effort passthrough)",
        description=(
            "Call domains_dns/<method> for the given domain. "
            "DNS methods are not publicly documented; 'index' is attempted by default. "
            "Use 'sweb call domains_dns <method>' for full control."
        ),
    )
    dns_parser.add_argument("domain", help="Domain name (e.g. example.com)")
    dns_parser.add_argument(
        "dns_method",
        nargs="?",
        default="index",
        help="DNS API method name (default: index)",
        metavar="<method>",
    )
    dns_parser.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="key=value",
        help=(
            "Extra parameter in 'key=value' form. "
            "Values are JSON-decoded if possible, else treated as strings. "
            "Repeatable."
        ),
    )

    def _handle_dns(client: Any, args: argparse.Namespace) -> Any:
        return cmd_domains_dns(client, args)

    dns_parser.set_defaults(func=_handle_dns)

    # Fall-through: no sub-subcommand given -> print help
    def _domains_no_subcommand(client: Any, args: argparse.Namespace) -> Any:
        domains_parser.print_help()
        raise SystemExit(3)

    domains_parser.set_defaults(func=_domains_no_subcommand)
