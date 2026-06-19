"""cli.py — Top-level CLI entry point for sweb-cli.

Implements the argparse root parser, global flags, dispatch to subcommands,
result printing, and exception-to-exit-code mapping as specified in ARCHITECTURE.md §9.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .config import load_config
from .client import SwebClient
from .errors import ApiError, AuthError, ConfigError


# ---------------------------------------------------------------------------
# Table rendering (human-friendly, --table mode)
# ---------------------------------------------------------------------------

def _render_domains_table(domains: list[dict[str, Any]]) -> str:
    """Render a list of domain dicts as an aligned ASCII table."""
    if not domains:
        return "(no domains)"
    # Use whatever keys are present; surface the domain-name field first.
    cols: list[str] = []
    preferred = ("fqdn", "fqdn_readable", "domain", "name")
    for p in preferred:
        if any(p in entry for entry in domains) and p not in cols:
            cols.append(p)
    for entry in domains:
        for k in entry:
            if k not in cols:
                cols.append(k)
    # Compute column widths
    widths: dict[str, int] = {c: len(c) for c in cols}
    rows: list[dict[str, str]] = []
    for entry in domains:
        row = {c: str(entry.get(c, "")) for c in cols}
        for c in cols:
            widths[c] = max(widths[c], len(row[c]))
        rows.append(row)
    sep = "  "
    header = sep.join(c.upper().ljust(widths[c]) for c in cols)
    divider = sep.join("-" * widths[c] for c in cols)
    lines = [header, divider]
    for row in rows:
        lines.append(sep.join(row[c].ljust(widths[c]) for c in cols))
    return "\n".join(lines)


def print_table(result: Any) -> None:
    """Print result in human-friendly table format.

    For a list of dicts (domain list), renders aligned columns.
    For anything else, falls back to JSON pretty-print.
    """
    if isinstance(result, list) and all(isinstance(r, dict) for r in result):
        print(_render_domains_table(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# Error output helper
# ---------------------------------------------------------------------------

def _print_error(msg: str) -> None:
    """Emit a JSON error object to stderr."""
    print(json.dumps({"error": msg}, ensure_ascii=False), file=sys.stderr)


# ---------------------------------------------------------------------------
# Parser construction
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    """Build and return the fully wired ArgumentParser.

    Registers global flags and all subcommand parsers via each command module's
    register() function.  Returns the root ArgumentParser before parse_args() is
    called so callers can inspect or extend it.
    """
    parser = argparse.ArgumentParser(
        prog="sweb",
        description="CLI for SpaceWeb (sweb.ru) JSON-RPC API",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # ------------------------------------------------------------------
    # Global flags (§9 table)
    # ------------------------------------------------------------------
    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument(
        "--json", "-j",
        dest="json_output",
        action="store_true",
        default=False,
        help="Output JSON to stdout (default behaviour; flag is a no-op when already default)",
    )
    output_group.add_argument(
        "--table",
        dest="table",
        action="store_true",
        default=False,
        help="Human-readable table/text output",
    )

    parser.add_argument(
        "--quiet",
        dest="quiet",
        action="store_true",
        default=False,
        help="Suppress non-error output (exit code only)",
    )
    parser.add_argument(
        "--login",
        dest="login",
        default=None,
        help="SpaceWeb login (email)",
    )
    parser.add_argument(
        "--password",
        dest="password",
        default=None,
        help="SpaceWeb account password",
    )
    parser.add_argument(
        "--token",
        dest="token",
        default=None,
        help="Bearer token (skips getToken exchange)",
    )
    parser.add_argument(
        "--base",
        dest="base",
        default="https://api.sweb.ru",
        help="API base URL (default: https://api.sweb.ru)",
    )
    parser.add_argument(
        "--timeout",
        dest="timeout",
        type=int,
        default=30,
        help="HTTP timeout in seconds (default: 30)",
    )
    parser.add_argument(
        "--verbose",
        dest="verbose",
        action="store_true",
        default=False,
        help="Log HTTP request/response details to stderr",
    )

    # ------------------------------------------------------------------
    # Subcommand registration
    # ------------------------------------------------------------------
    subparsers = parser.add_subparsers(
        title="commands",
        metavar="<command>",
    )

    # Lazy import to avoid circular dependency; all command modules are leaf nodes.
    from .commands import auth as _auth_mod          # noqa: PLC0415
    from .commands import domains as _domains_mod    # noqa: PLC0415
    from .commands import dns as _dns_mod            # noqa: PLC0415
    from .commands import sections as _sections_mod  # noqa: PLC0415
    from .commands import discover as _discover_mod  # noqa: PLC0415
    from .commands import raw as _raw_mod            # noqa: PLC0415

    # client_factory is a closure over parsed args — resolved at dispatch time.
    # We pass a placeholder that main() will overwrite; each register() stores
    # client_factory in the func closure, not in a module-level variable.
    # The actual factory is injected via _make_client_factory() once args are known.
    # Because register() needs a callable at parse time we provide a sentinel and
    # replace it per-dispatch in main().  Simpler: just pass None and let main()
    # build the client itself and pass it to args.func(client, args).
    # Per ARCHITECTURE.md §7–8 the handler signature is func(client, args).
    # Therefore register() stores a *wrapper* func(client, args) on args.func.
    _auth_mod.register(subparsers, client_factory=None)
    _domains_mod.register(subparsers, client_factory=None)
    _dns_mod.register(subparsers, client_factory=None)
    _sections_mod.register(subparsers, client_factory=None)
    _discover_mod.register(subparsers, client_factory=None)
    _raw_mod.register(subparsers, client_factory=None)

    return parser


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:  # noqa: C901
    """Parse args, build config + client, dispatch, print result, exit.

    Implements the dispatch flow from ARCHITECTURE.md §9 exactly.
    """
    parser = build_parser()
    args = parser.parse_args()

    if not hasattr(args, "func"):
        parser.print_help()
        sys.exit(3)

    try:
        config = load_config(args)

        # Verbose: inject verbose flag into client so _post can log.
        # We monkey-patch via a module-level verbosity flag that SwebClient reads.
        # Simpler: pass verbose through client constructor — but ARCHITECTURE.md
        # §6 does not list verbose in __init__.  We attach it as an attribute post-init.
        client = SwebClient(
            login=config.login,
            password=config.password,
            token=config.token,
            base=config.base,
            timeout=config.timeout,
        )
        # Attach verbose flag so _post can log when requested (optional enhancement).
        client._verbose = getattr(args, "verbose", False)  # type: ignore[attr-defined]

        result = args.func(client, args)

        if not args.quiet:
            if result is None:
                # Handler returning None prints nothing; exit 0 (§9 contract).
                pass
            elif args.table:
                print_table(result)
            else:
                print(json.dumps(result, ensure_ascii=False, indent=2))

        sys.exit(0)

    except AuthError as exc:
        _print_error(str(exc))
        sys.exit(2)
    except ApiError as exc:
        _print_error(str(exc))
        sys.exit(1)
    except ConfigError as exc:
        _print_error(str(exc))
        sys.exit(3)
    except KeyboardInterrupt:
        sys.exit(130)
