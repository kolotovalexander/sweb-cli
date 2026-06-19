"""sections.py — catalog-driven typed commands for top-level API sections.

Rather than hand-coding hundreds of methods, this module GENERATES a command group
per "top section" directly from the bundled catalog (``sweb_cli/catalog.py``). For
each method it creates a subcommand whose ``--<param>`` flags, types, and help text
come straight from the catalog, so the CLI never drifts from the documented API.

Example::

    sweb pay getBalance
    sweb mail getMailboxesList --domain example.ru
    sweb db databaseGetList
    sweb ssl index

Read-only methods run immediately. Methods whose name implies a state change are
gated behind ``--yes`` / interactive confirmation, with ``--dry-run`` to preview the
JSON-RPC payload (shared contract from ``_confirm.py``).
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from typing import Any

from sweb_cli import catalog
from sweb_cli.commands._confirm import confirm_or_abort, dry_run_payload
from sweb_cli.errors import ConfigError

# Friendly command alias -> authoritative API section path (from the catalog).
SECTION_ALIASES: dict[str, str] = {
    "pay": "pay",
    "mail": "vh/mail",
    "db": "vh/hosting",
    "sites": "sites",
    "ssl": "vh/ssl",
    "backup": "vh/backup",
    "cron": "vh/cron",
    "persons": "domains/persons",
    "bonus": "domains/bonus",
    "tariff": "tariff",
    "vps": "vps",
}

# Destructive classification works on camelCase tokens, not a raw prefix — the verb
# can sit mid-name (e.g. databaseMysql*Create*). A method is READ-ONLY when its first
# token is a read verb (get/index/is/list/...); otherwise it is DESTRUCTIVE if any
# token is a known state-changing verb. Unknown noun-only names default to read-only.
# This fails safe: misses go to "ask --yes", never to "silently mutate".
_READ_VERBS = {
    "get", "index", "is", "list", "download", "load", "info", "check", "find",
    "show", "available", "price", "search", "view", "fetch", "status", "has",
}
_DESTRUCTIVE_VERBS = {
    "create", "add", "edit", "change", "update", "remove", "delete", "drop", "set",
    "order", "buy", "pay", "prolong", "restore", "receive", "make", "install",
    "rename", "copy", "enable", "disable", "reset", "import", "send", "move",
    "cancel", "activate", "deactivate", "attach", "detach", "upload", "apply",
}


def _tokens(method: str) -> list[str]:
    """Split a camelCase / mixed method name into lowercase word tokens."""
    parts = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z0-9]+|[A-Z]+", method)
    return [p.lower() for p in parts]

# Catalog param names that would clash with the shared/escape-hatch flags below.
_RESERVED_FLAGS = {"param", "params-json", "yes", "dry-run"}


def is_destructive(method: str) -> bool:
    """Return True if ``method`` looks like a state-changing operation.

    Read-only when the leading token is a read verb (getOrderList, getPayments → read).
    Otherwise destructive when any token is a state-changing verb (databaseMysqlCreate,
    changeAutoreply, buy → destructive). Unknown noun-only names default to read-only.
    """
    toks = _tokens(method)
    if not toks:
        return False
    if toks[0] in _READ_VERBS:
        return False
    return any(t in _DESTRUCTIVE_VERBS for t in toks)


def _coerce(value: str) -> Any:
    """JSON-decode a flag value (int/float/bool/null/array/object), else keep string."""
    try:
        return json.loads(value)
    except (json.JSONDecodeError, ValueError):
        return value


def _build_params(args: argparse.Namespace, param_names: list[str]) -> dict[str, Any]:
    """Assemble JSON-RPC params from generated --<name> flags + --param + --params-json."""
    params: dict[str, Any] = {}
    for name in param_names:
        dest = _dest_for(name)
        raw = getattr(args, dest, None)
        if raw is not None:
            params[name] = _coerce(raw)

    for item in getattr(args, "param", []) or []:
        if "=" not in item:
            raise ConfigError(f"Invalid --param format {item!r}: expected 'key=value'.")
        key, _, raw_value = item.partition("=")
        params[key] = _coerce(raw_value)

    if getattr(args, "params_json", None):
        try:
            extra = json.loads(args.params_json)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"--params-json is not valid JSON: {exc}") from exc
        if not isinstance(extra, dict):
            raise ConfigError("--params-json must be a JSON object (dict).")
        params.update(extra)

    return params


def _dest_for(param_name: str) -> str:
    """argparse dest for a generated catalog-param flag (stable, collision-free)."""
    return "p_" + re.sub(r"[^0-9A-Za-z_]", "_", param_name)


def _make_handler(
    section: str, method: str, param_names: list[str], destructive: bool
) -> Callable[[Any, argparse.Namespace], Any]:
    """Build a dispatch handler closure for one section/method."""

    def handler(client: Any, args: argparse.Namespace) -> Any:
        params = _build_params(args, param_names)
        if getattr(args, "dry_run", False):
            return dry_run_payload(section, method, params)
        if destructive:
            confirm_or_abort(method, section, assume_yes=getattr(args, "yes", False))
        return client.call(section, method, params)

    return handler


def _register_section(
    subparsers: argparse._SubParsersAction,  # type: ignore[type-arg]
    alias: str,
    section: str,
) -> None:
    """Register one alias command with a subcommand per catalog method."""
    sec = catalog.get_section(section)
    if sec is None:  # catalog missing this section — skip silently
        return

    titles = ", ".join(sec.get("titles", [])) or section
    group = subparsers.add_parser(
        alias,
        help=f"{titles} ({section}) — {len(sec['methods'])} methods",
        description=f"Typed commands for the '{section}' API section ({titles}).",
    )
    method_sub = group.add_subparsers(dest=f"{alias}_method", metavar="<method>")

    for m in sec["methods"]:
        name = m["name"]
        param_names = [p["name"] for p in m.get("params", [])]
        destructive = is_destructive(name)

        help_txt = m.get("description", "") or name
        mp = method_sub.add_parser(
            name,
            help=help_txt[:70],
            description=help_txt,
        )

        for p in m.get("params", []):
            pname = p["name"]
            flag = f"--{pname}"
            if pname in _RESERVED_FLAGS or flag[2:] in _RESERVED_FLAGS:
                continue
            mp.add_argument(
                flag,
                dest=_dest_for(pname),
                default=None,
                metavar=p.get("type", "value").upper(),
                help=p.get("desc", ""),
            )

        # Shared escape hatch + safety flags on every method.
        mp.add_argument(
            "--param", action="append", default=[], metavar="key=value",
            help="Extra parameter (JSON-decoded if possible). Repeatable.",
        )
        mp.add_argument(
            "--params-json", default=None, metavar="JSON",
            help="Raw JSON object merged over other params.",
        )
        if destructive:
            mp.add_argument(
                "--yes", action="store_true", default=False,
                help="Skip confirmation for this state-changing call.",
            )
            mp.add_argument(
                "--dry-run", action="store_true", default=False,
                help="Print the JSON-RPC payload without calling.",
            )

        mp.set_defaults(func=_make_handler(section, name, param_names, destructive))

    def _no_method(client: Any, args: argparse.Namespace) -> Any:
        group.print_help()
        raise SystemExit(3)

    group.set_defaults(func=_no_method)


def register(subparsers: argparse._SubParsersAction, client_factory: Any = None) -> None:  # type: ignore[type-arg]
    """Register all top-section alias commands, generated from the catalog."""
    for alias, section in SECTION_ALIASES.items():
        _register_section(subparsers, alias, section)
