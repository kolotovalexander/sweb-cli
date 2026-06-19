"""
commands/raw.py — Generic JSON-RPC passthrough subcommand.

Exposes:
    register(subparsers, client_factory)  — wire up 'call' parser
    cmd_raw_call(client, args)            — sweb call <section> <method> [--param k=v ...] [--params-json '{...}']
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from sweb_cli.catalog import get_method, get_section, method_names, suggest_sections
from sweb_cli.errors import ConfigError
from sweb_cli.commands.domains import parse_params


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


def cmd_raw_call(client: Any, args: argparse.Namespace) -> Any:
    """
    Generic JSON-RPC escape hatch.

    Build params:
      1. Start with parse_params(args.param) from --param k=v pairs.
      2. If --params-json is given, parse it as a JSON object and merge
         (update) over the --param values — --params-json wins on conflict.

    Dispatches client.call(section, method, params) and returns result as-is.

    Args:
        client: SwebClient instance.
        args:   Namespace with attributes:
                  section      str           — API section (e.g. "domains", "pay")
                  method       str           — RPC method name (e.g. "index")
                  param        list[str]     — ["key=value", ...] pairs
                  params_json  str | None    — raw JSON object string (merged over --param)
                  no_validate  bool          — skip catalog validation when True
    """
    if not args.no_validate:
        if get_section(args.section) is None:
            suggestions = suggest_sections(args.section)
            hint = (
                f" Did you mean: {', '.join(suggestions)}?"
                if suggestions
                else " Run 'sweb sections' to list sections."
            )
            raise ConfigError(f"Unknown section '{args.section}'.{hint}")
        elif get_method(args.section, args.method) is None:
            available = ", ".join(method_names(args.section))
            raise ConfigError(
                f"Unknown method '{args.method}' in section '{args.section}'. "
                f"Available: {available}. Use --no-validate to call anyway."
            )

    params: dict[str, Any] = parse_params(args.param)

    if args.params_json:
        try:
            extra: Any = json.loads(args.params_json)
        except json.JSONDecodeError as exc:
            raise ConfigError(
                f"--params-json is not valid JSON: {exc}"
            ) from exc
        if not isinstance(extra, dict):
            raise ConfigError(
                "--params-json must be a JSON object (dict), "
                f"got {type(extra).__name__}."
            )
        params.update(extra)

    return client.call(args.section, args.method, params)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register(subparsers: argparse._SubParsersAction, client_factory: Any) -> None:  # type: ignore[type-arg]
    """
    Register the 'call' subparser — generic JSON-RPC passthrough.

    client_factory: callable() -> SwebClient — created lazily at dispatch time.

    Usage:
        sweb call <section> <method> [--param k=v ...] [--params-json '{...}']

    Examples:
        sweb call domains index
        sweb call pay index
        sweb call vps index --param id=12345
        sweb call domains_dns index --params-json '{"domain":"example.com","type":"A"}'
    """
    call_parser = subparsers.add_parser(
        "call",
        help="Generic JSON-RPC passthrough to any API section/method",
        description=(
            "Call any SpaceWeb API section and method directly. "
            "Useful for sections not covered by named subcommands "
            "(e.g. hosting, mail, ssl, vps, backup, cron, disk_usage, "
            "vps_backup, vps_ssl, vps_monitoring, pay).\n\n"
            "Section/method names are validated against the bundled API catalog before "
            "the network call is made. Use --no-validate to bypass validation for new "
            "or undocumented methods (forward-compat escape hatch)."
        ),
        epilog=(
            "Examples:\n"
            "  sweb call domains index\n"
            "  sweb call pay index\n"
            "  sweb call vps index --param id=12345\n"
            "  sweb call domains/dns index --params-json '{\"domain\":\"example.com\"}'\n"
            "  sweb call domains/dns info --param domain=example.ru\n"
            "  sweb call new/section newMethod --no-validate\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    call_parser.add_argument(
        "section",
        help=(
            "API section name (e.g. domains, pay, hosting, mail, ssl, "
            "vps, backup, cron, disk_usage, domains/dns, vps_backup, "
            "vps_ssl, vps_monitoring). Run 'sweb sections' to list all known sections."
        ),
    )
    call_parser.add_argument(
        "method",
        help="RPC method name within the section (e.g. index, move)",
    )
    call_parser.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="key=value",
        help=(
            "Parameter in 'key=value' form. Values are JSON-decoded if possible, "
            "else treated as strings. Repeatable. "
            "Example: --param id=42 --param enabled=true"
        ),
    )
    call_parser.add_argument(
        "--params-json",
        default=None,
        metavar="JSON",
        help=(
            "Raw JSON object string merged OVER --param values (wins on conflict). "
            "Example: --params-json '{\"domain\":\"example.com\",\"type\":\"A\"}'"
        ),
    )
    call_parser.add_argument(
        "--no-validate",
        action="store_true",
        default=False,
        help=(
            "Skip catalog validation and call the section/method directly "
            "(for new/undocumented methods)."
        ),
    )

    def _handle_call(client: Any, args: argparse.Namespace) -> Any:
        return cmd_raw_call(client, args)

    call_parser.set_defaults(func=_handle_call)
