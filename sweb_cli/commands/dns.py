"""
commands/dns.py — Typed DNS subcommands for SpaceWeb's domains/dns API section.

Exposes:
    register(subparsers, client_factory)  — wire up 'dns' parser tree

Subcommands:
    sweb dns list   <domain>             — list zone records (domains/dns · info)
    sweb dns export <domain>             — export zone file  (domains/dns · getFile)
    sweb dns set-mx  <domain> ...        — edit MX record    (domains/dns · editMx)
    sweb dns set-txt <domain> ...        — edit TXT record   (domains/dns · editTxt)
    sweb dns set-ns  <domain> ...        — edit NS record    (domains/dns · editNS)
    sweb dns set-srv <domain> ...        — edit SRV record   (domains/dns · editSrv)
    sweb dns set-main <domain> ...       — edit A/AAAA/CNAME (domains/dns · editMain)

All set-* commands share --yes / --dry-run safety flags.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from sweb_cli.errors import ConfigError

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_SECTION = "domains/dns"

# ---------------------------------------------------------------------------
# Safety helper: confirm / dry-run for destructive write commands
# ---------------------------------------------------------------------------


def _write_call(
    client: Any,
    args: argparse.Namespace,
    method: str,
    params: dict[str, Any],
) -> Any:
    """Shared safety gate for all set-* DNS write commands.

    Behaviour:
    - ``--dry-run``: print params and return a dry-run dict without calling the API.
    - ``--yes``: call immediately.
    - Otherwise (interactive TTY): prompt on stderr; abort on anything other than y/yes.
    - Non-TTY without ``--yes``: raise ConfigError (refuse to block on stdin).

    Args:
        client: SwebClient instance.
        args:   Namespace that must carry ``dry_run`` and ``yes`` attributes.
        method: JSON-RPC method name within ``domains/dns``.
        params: Already-assembled params dict (includes domain, action, index).

    Returns:
        API result on success, or a ``{"dry_run": True, ...}`` dict.

    Raises:
        ConfigError: User aborted, or non-interactive without ``--yes``.
    """
    domain: str = params.get("domain", "<unknown>")

    if args.dry_run:
        return {
            "dry_run": True,
            "section": _SECTION,
            "method": method,
            "params": params,
        }

    if args.yes:
        return client.call(_SECTION, method, params)

    # Interactive gate
    if not sys.stdin.isatty():
        raise ConfigError(
            "refusing destructive DNS write without --yes (non-interactive)"
        )

    sys.stderr.write(f"Apply {method} to {domain}? [y/N] ")
    sys.stderr.flush()
    reply = input().strip().lower()
    if reply not in ("y", "yes"):
        raise ConfigError("aborted by user")

    return client.call(_SECTION, method, params)


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def cmd_dns_list(client: Any, args: argparse.Namespace) -> Any:
    """Return all DNS zone records for a domain.

    Calls domains/dns · info and returns an array of current zone records.
    The CLI renders the result as a table under --table.
    """
    return client.call(_SECTION, "info", {"domain": args.domain})


def cmd_dns_export(client: Any, args: argparse.Namespace) -> Any:
    """Export the raw zone file for a domain.

    Calls domains/dns · getFile and returns a dict with:
      - mimetype: MIME type string
      - content:  zone file text
      - name:     suggested filename
    """
    return client.call(_SECTION, "getFile", {"domain": args.domain})


def cmd_dns_set_mx(client: Any, args: argparse.Namespace) -> Any:
    """Edit (add/delete) an MX record via domains/dns · editMx.

    Required args: domain, priority, value
    Optional args: subdomain
    Shared safety args: action, index, yes, dry_run
    """
    params: dict[str, Any] = {
        "domain": args.domain,
        "action": args.action,
        "index": args.index,
        "priority": args.priority,
        "value": args.value,
    }
    if args.subdomain is not None:
        params["subDomain"] = args.subdomain
    return _write_call(client, args, "editMx", params)


def cmd_dns_set_txt(client: Any, args: argparse.Namespace) -> Any:
    """Edit (add/delete) a TXT record via domains/dns · editTxt.

    Required args: domain, value
    Optional args: subdomain
    Shared safety args: action, index, yes, dry_run
    """
    params: dict[str, Any] = {
        "domain": args.domain,
        "action": args.action,
        "index": args.index,
        "value": args.value,
    }
    if args.subdomain is not None:
        params["subDomain"] = args.subdomain
    return _write_call(client, args, "editTxt", params)


def cmd_dns_set_ns(client: Any, args: argparse.Namespace) -> Any:
    """Edit (add/delete) an NS record via domains/dns · editNS.

    Required args: domain, value
    Optional args: subdomain
    Shared safety args: action, index, yes, dry_run
    """
    params: dict[str, Any] = {
        "domain": args.domain,
        "action": args.action,
        "index": args.index,
        "value": args.value,
    }
    if args.subdomain is not None:
        params["subDomain"] = args.subdomain
    return _write_call(client, args, "editNS", params)


def cmd_dns_set_srv(client: Any, args: argparse.Namespace) -> Any:
    """Edit (add/delete) an SRV record via domains/dns · editSrv.

    Required args: domain, priority, ttl, weight, target, service, protocol, port
    Optional args: subdomain
    Shared safety args: action, index, yes, dry_run
    """
    params: dict[str, Any] = {
        "domain": args.domain,
        "action": args.action,
        "index": args.index,
        "priority": args.priority,
        "ttl": args.ttl,
        "weight": args.weight,
        "target": args.target,
        "service": args.service,
        "protocol": args.protocol,
        "port": args.port,
    }
    if args.subdomain is not None:
        params["subDomain"] = args.subdomain
    return _write_call(client, args, "editSrv", params)


def cmd_dns_set_main(client: Any, args: argparse.Namespace) -> Any:
    """Edit (add/delete) an A/AAAA/CNAME/etc. record via domains/dns · editMain.

    Required args: domain, type, value
    Optional args: name, prefix
    Shared safety args: action, index, yes, dry_run
    """
    params: dict[str, Any] = {
        "domain": args.domain,
        "action": args.action,
        "index": args.index,
        "type": args.type,
        "value": args.value,
    }
    if args.name is not None:
        params["name"] = args.name
    if args.prefix is not None:
        params["prefix"] = args.prefix
    return _write_call(client, args, "editMain", params)


# ---------------------------------------------------------------------------
# Shared argument helpers
# ---------------------------------------------------------------------------


def _add_write_args(parser: argparse.ArgumentParser) -> None:
    """Add shared safety and targeting flags to a set-* parser.

    Adds: --action, --index, --yes, --dry-run
    """
    parser.add_argument(
        "--action",
        choices=["edit", "add", "delete"],
        default="edit",
        help="Operation type: edit (default), add, or delete.",
    )
    parser.add_argument(
        "--index",
        type=int,
        default=0,
        metavar="N",
        help="Record index within the zone (default: 0).",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        default=False,
        help="Skip confirmation prompt and apply immediately.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        dest="dry_run",
        help=(
            "Print the JSON-RPC params payload and exit without making any "
            "network call."
        ),
    )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register(subparsers: argparse._SubParsersAction, client_factory: Any) -> None:  # type: ignore[type-arg]
    """Register the 'dns' subparser and all its sub-subcommands.

    client_factory: callable() -> SwebClient — created lazily at dispatch time.

    Tree:
        sweb dns list   <domain>
        sweb dns export <domain>
        sweb dns set-mx  <domain> --priority P --value V [--subdomain S] ...
        sweb dns set-txt <domain> --value V [--subdomain S] ...
        sweb dns set-ns  <domain> --value V [--subdomain S] ...
        sweb dns set-srv <domain> --priority P --ttl T --weight W --target TGT
                                  --service SVC --protocol PROTO --port PORT
                                  [--subdomain S] ...
        sweb dns set-main <domain> --type TYPE --value V [--name NAME]
                                   [--prefix PREFIX] ...
    """
    dns_parser = subparsers.add_parser(
        "dns",
        help="Typed DNS record management (domains/dns API section)",
        description=(
            "Manage DNS zone records for SpaceWeb-hosted domains via the "
            "domains/dns API section. Use 'list' to inspect current records "
            "and 'set-*' commands to add, edit, or delete them. "
            "All set-* commands require --yes or prompt for confirmation."
        ),
    )
    dns_sub = dns_parser.add_subparsers(
        dest="dns_command",
        metavar="<subcommand>",
    )

    # ------------------------------------------------------------------
    # sweb dns list <domain>
    # ------------------------------------------------------------------
    list_parser = dns_sub.add_parser(
        "list",
        help="List all DNS zone records for a domain",
        description=(
            "Fetch all current DNS zone records for the given domain via "
            "domains/dns · info. Renders as a table under --table."
        ),
    )
    list_parser.add_argument("domain", help="Domain name (e.g. example.com)")
    list_parser.set_defaults(func=lambda client, args: cmd_dns_list(client, args))

    # ------------------------------------------------------------------
    # sweb dns export <domain>
    # ------------------------------------------------------------------
    export_parser = dns_sub.add_parser(
        "export",
        help="Export raw zone file for a domain",
        description=(
            "Download the zone file for the given domain via "
            "domains/dns · getFile. Returns {mimetype, content, name}."
        ),
    )
    export_parser.add_argument("domain", help="Domain name (e.g. example.com)")
    export_parser.set_defaults(func=lambda client, args: cmd_dns_export(client, args))

    # ------------------------------------------------------------------
    # sweb dns set-mx <domain> --priority P --value V [--subdomain S]
    # ------------------------------------------------------------------
    set_mx_parser = dns_sub.add_parser(
        "set-mx",
        help="Add/edit/delete an MX record",
        description=(
            "Modify an MX record via domains/dns · editMx. "
            "Requires --priority and --value. "
            "Pass --action add to create a new record, --action delete to remove. "
            "DESTRUCTIVE — prompts for confirmation unless --yes is supplied."
        ),
    )
    set_mx_parser.add_argument("domain", help="Domain name (e.g. example.com)")
    set_mx_parser.add_argument(
        "--priority",
        required=True,
        type=int,
        metavar="P",
        help="MX priority (lower = higher priority).",
    )
    set_mx_parser.add_argument(
        "--value",
        required=True,
        metavar="V",
        help="Mail server hostname (e.g. mail.example.com).",
    )
    set_mx_parser.add_argument(
        "--subdomain",
        default=None,
        metavar="S",
        help="Subdomain prefix (omit for apex).",
    )
    _add_write_args(set_mx_parser)
    set_mx_parser.set_defaults(func=lambda client, args: cmd_dns_set_mx(client, args))

    # ------------------------------------------------------------------
    # sweb dns set-txt <domain> --value V [--subdomain S]
    # ------------------------------------------------------------------
    set_txt_parser = dns_sub.add_parser(
        "set-txt",
        help="Add/edit/delete a TXT record",
        description=(
            "Modify a TXT record via domains/dns · editTxt. "
            "Requires --value. "
            "DESTRUCTIVE — prompts for confirmation unless --yes is supplied."
        ),
    )
    set_txt_parser.add_argument("domain", help="Domain name (e.g. example.com)")
    set_txt_parser.add_argument(
        "--value",
        required=True,
        metavar="V",
        help="TXT record value string.",
    )
    set_txt_parser.add_argument(
        "--subdomain",
        default=None,
        metavar="S",
        help="Subdomain prefix (omit for apex).",
    )
    _add_write_args(set_txt_parser)
    set_txt_parser.set_defaults(func=lambda client, args: cmd_dns_set_txt(client, args))

    # ------------------------------------------------------------------
    # sweb dns set-ns <domain> --value V [--subdomain S]
    # ------------------------------------------------------------------
    set_ns_parser = dns_sub.add_parser(
        "set-ns",
        help="Add/edit/delete an NS record",
        description=(
            "Modify an NS record via domains/dns · editNS. "
            "Requires --value. "
            "DESTRUCTIVE — prompts for confirmation unless --yes is supplied."
        ),
    )
    set_ns_parser.add_argument("domain", help="Domain name (e.g. example.com)")
    set_ns_parser.add_argument(
        "--value",
        required=True,
        metavar="V",
        help="Nameserver hostname (e.g. ns1.example.com).",
    )
    set_ns_parser.add_argument(
        "--subdomain",
        default=None,
        metavar="S",
        help="Subdomain prefix (omit for apex).",
    )
    _add_write_args(set_ns_parser)
    set_ns_parser.set_defaults(func=lambda client, args: cmd_dns_set_ns(client, args))

    # ------------------------------------------------------------------
    # sweb dns set-srv <domain> --priority P --ttl T --weight W
    #                           --target TGT --service SVC
    #                           --protocol PROTO --port PORT
    #                           [--subdomain S]
    # ------------------------------------------------------------------
    set_srv_parser = dns_sub.add_parser(
        "set-srv",
        help="Add/edit/delete an SRV record",
        description=(
            "Modify an SRV record via domains/dns · editSrv. "
            "All of --priority, --ttl, --weight, --target, --service, "
            "--protocol, and --port are required. "
            "DESTRUCTIVE — prompts for confirmation unless --yes is supplied."
        ),
    )
    set_srv_parser.add_argument("domain", help="Domain name (e.g. example.com)")
    set_srv_parser.add_argument(
        "--priority",
        required=True,
        type=int,
        metavar="P",
        help="SRV priority.",
    )
    set_srv_parser.add_argument(
        "--ttl",
        required=True,
        type=int,
        metavar="T",
        help="Time to live in seconds.",
    )
    set_srv_parser.add_argument(
        "--weight",
        required=True,
        type=int,
        metavar="W",
        help="SRV weight.",
    )
    set_srv_parser.add_argument(
        "--target",
        required=True,
        metavar="TGT",
        help="Target hostname.",
    )
    set_srv_parser.add_argument(
        "--service",
        required=True,
        metavar="SVC",
        help="Service name (e.g. _sip).",
    )
    set_srv_parser.add_argument(
        "--protocol",
        required=True,
        metavar="PROTO",
        help="Protocol (e.g. _tcp, _udp).",
    )
    set_srv_parser.add_argument(
        "--port",
        required=True,
        type=int,
        metavar="PORT",
        help="Service port number.",
    )
    set_srv_parser.add_argument(
        "--subdomain",
        default=None,
        metavar="S",
        help="Subdomain prefix (omit for apex).",
    )
    _add_write_args(set_srv_parser)
    set_srv_parser.set_defaults(func=lambda client, args: cmd_dns_set_srv(client, args))

    # ------------------------------------------------------------------
    # sweb dns set-main <domain> --type TYPE --value V
    #                            [--name NAME] [--prefix PREFIX]
    # ------------------------------------------------------------------
    set_main_parser = dns_sub.add_parser(
        "set-main",
        help="Add/edit/delete an A, AAAA, CNAME or similar record",
        description=(
            "Modify a main record (A, AAAA, CNAME, etc.) via "
            "domains/dns · editMain. "
            "Requires --type and --value. "
            "DESTRUCTIVE — prompts for confirmation unless --yes is supplied."
        ),
    )
    set_main_parser.add_argument("domain", help="Domain name (e.g. example.com)")
    set_main_parser.add_argument(
        "--type",
        required=True,
        metavar="TYPE",
        help="Record type (e.g. A, AAAA, CNAME).",
    )
    set_main_parser.add_argument(
        "--value",
        required=True,
        metavar="V",
        help="Record value (IP address or hostname).",
    )
    set_main_parser.add_argument(
        "--name",
        default=None,
        metavar="NAME",
        help="Record name override (optional).",
    )
    set_main_parser.add_argument(
        "--prefix",
        default=None,
        metavar="PREFIX",
        help="Subdomain prefix (optional).",
    )
    _add_write_args(set_main_parser)
    set_main_parser.set_defaults(
        func=lambda client, args: cmd_dns_set_main(client, args)
    )

    # ------------------------------------------------------------------
    # Fall-through: no sub-subcommand given -> print help
    # ------------------------------------------------------------------
    def _dns_no_subcommand(client: Any, args: argparse.Namespace) -> Any:
        dns_parser.print_help()
        raise SystemExit(3)

    dns_parser.set_defaults(func=_dns_no_subcommand)
