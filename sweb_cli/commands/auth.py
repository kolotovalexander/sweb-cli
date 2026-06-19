"""auth.py — credential lifecycle commands: login, status, logout.

These make the CLI usable without juggling env vars on every call:

    sweb auth login            # prompt for login+password, cache a token,
                               # persist the login to config.json
    sweb domains list          # ...subsequent calls need NO env vars
    sweb auth status           # show resolved login + token-cache state
    sweb auth status --check   # additionally verify the cached token is live
    sweb auth logout           # delete the cached token (--forget also clears login)

The account password is never written to disk — only the exchanged bearer token is
cached (0600), and only the non-secret login is persisted to config.json.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from typing import Any

from sweb_cli import config
from sweb_cli.client import SwebClient
from sweb_cli.errors import ApiError, AuthError, ConfigError


def _env_flags() -> dict[str, bool]:
    """Report which SWEB_* env vars are set (booleans only — never their values)."""
    return {
        "SWEB_LOGIN": bool(os.environ.get("SWEB_LOGIN")),
        "SWEB_PASSWORD": bool(os.environ.get("SWEB_PASSWORD")),
        "SWEB_TOKEN": bool(os.environ.get("SWEB_TOKEN")),
    }


def cmd_login(client: Any, args: argparse.Namespace) -> Any:
    """Exchange login+password for a token, cache it, and persist the login.

    Resolution: --login flag > already-resolved client.login (env/config) > prompt.
    Password: client.password (from --password/env) > getpass prompt. Never printed
    or stored on disk.
    """
    login: str | None = args.login or client.login
    if not login:
        if not sys.stdin.isatty():
            raise ConfigError("no login given and not a TTY; pass --login")
        login = input("SpaceWeb login: ").strip()
    if not login:
        raise ConfigError("login is required")

    password: str | None = client.password
    if not password:
        if not sys.stdin.isatty():
            raise ConfigError("no password available and not a TTY; set SWEB_PASSWORD")
        password = getpass.getpass(f"SpaceWeb password for {login}: ")
    if not password:
        raise ConfigError("password is required")

    fresh = SwebClient(login=login, password=password, base=client.base, timeout=client.timeout)
    fresh.get_token()  # caches token at ~/.config/sweb-cli/token.json (0600)

    # Persist the (non-secret) login so future calls resolve it without env vars.
    if not args.no_save_login:
        config.write_config({"login": login})

    return {
        "status": "ok",
        "login": login,
        "token_cached": True,
        "token_cache": str(config.token_cache_path()),
        "login_persisted": not args.no_save_login,
        "config_file": str(config.config_file_path()),
    }


def cmd_status(client: Any, args: argparse.Namespace) -> Any:
    """Report resolved login, token-cache state, and (optionally) live validity."""
    cached_for = config.cached_token_login()
    resolved_login = client.login
    result: dict[str, Any] = {
        "resolved_login": resolved_login,
        "has_cached_token": cached_for is not None,
        "cached_token_login": cached_for,
        "token_usable_without_password": bool(
            resolved_login and cached_for == resolved_login
        ),
        "base": client.base,
        "config_file": str(config.config_file_path()),
        "config_exists": config.config_file_path().exists(),
        "token_cache": str(config.token_cache_path()),
        "env": _env_flags(),
    }

    if getattr(args, "check", False):
        # Verify the cached/resolved credentials by a lightweight live read.
        try:
            client.call("pay", "getBalance", {})
            result["check"] = "ok"
        except AuthError as exc:
            result["check"] = f"auth-failed: {exc}"
        except ApiError as exc:
            result["check"] = f"api-error: {exc}"

    return result


def cmd_logout(client: Any, args: argparse.Namespace) -> Any:
    """Delete the cached token; with --forget also clear the saved login."""
    removed = config.delete_cached_token()
    forgot = False
    if getattr(args, "forget", False):
        config.remove_config_keys(["login"])
        forgot = True
    return {"logged_out": removed, "forgot_login": forgot}


def register(subparsers: argparse._SubParsersAction, client_factory: Any = None) -> None:  # type: ignore[type-arg]
    """Register the 'auth' command group: login / status / logout."""
    auth = subparsers.add_parser(
        "auth",
        help="Credential lifecycle: login, status, logout",
        description="Manage SpaceWeb credentials: obtain/cache a token, inspect, clear.",
    )
    sub = auth.add_subparsers(dest="auth_command", metavar="<subcommand>")

    p_login = sub.add_parser(
        "login",
        help="Prompt for credentials, cache a token, persist the login",
        description=(
            "Exchange login+password for a bearer token and cache it (0600). "
            "The login is also saved to config.json so later calls need no env vars. "
            "The password is never written to disk."
        ),
    )
    p_login.add_argument("--login", default=None, help="SpaceWeb login (else prompt)")
    p_login.add_argument(
        "--no-save-login", action="store_true", default=False,
        help="Do not persist the login to config.json",
    )
    p_login.set_defaults(func=cmd_login)

    p_status = sub.add_parser(
        "status",
        help="Show resolved login and token-cache state",
        description="Report which login is resolved, whether a token is cached, and env state.",
    )
    p_status.add_argument(
        "--check", action="store_true", default=False,
        help="Verify the cached token with a live read (pay/getBalance)",
    )
    p_status.set_defaults(func=cmd_status)

    p_logout = sub.add_parser(
        "logout",
        help="Delete the cached token",
        description="Remove the cached bearer token. With --forget, also clear the saved login.",
    )
    p_logout.add_argument(
        "--forget", action="store_true", default=False,
        help="Also remove the saved login from config.json",
    )
    p_logout.set_defaults(func=cmd_logout)

    def _no_subcommand(client: Any, args: argparse.Namespace) -> Any:
        auth.print_help()
        raise SystemExit(3)

    auth.set_defaults(func=_no_subcommand)
