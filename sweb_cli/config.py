"""
config.py — Credential/token resolution and caching for sweb-cli.

Precedence (highest → lowest):
    1. CLI flags  : --login, --password, --token  (argparse.Namespace)
    2. Env vars   : SWEB_LOGIN, SWEB_PASSWORD, SWEB_TOKEN
    3. Config file: ~/.config/sweb-cli/config.json

Token cache:
    ~/.config/sweb-cli/token.json  (perms 0600, keyed by login)
    Format: {"login": "...", "token": "..."}
    Password is NEVER stored in the token cache.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import stat
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

from .errors import ConfigError

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_CONFIG_DIR = pathlib.Path(os.path.expanduser("~/.config/sweb-cli"))
_CONFIG_FILE = _CONFIG_DIR / "config.json"
_TOKEN_CACHE = _CONFIG_DIR / "token.json"


def config_file_path() -> pathlib.Path:
    """Return the path to the user config file: ~/.config/sweb-cli/config.json."""
    return _CONFIG_FILE


def token_cache_path() -> pathlib.Path:
    """Return the path to the token cache file: ~/.config/sweb-cli/token.json."""
    return _TOKEN_CACHE


# ---------------------------------------------------------------------------
# Config dataclass
# ---------------------------------------------------------------------------


@dataclass
class Config:
    """Resolved configuration for a sweb-cli invocation.

    Fields:
        login:    SpaceWeb account login (email).  None if not supplied.
        password: SpaceWeb account password.        None if not supplied.
        token:    Pre-supplied bearer token.        None if not supplied.
        base:     API base URL.
        timeout:  HTTP request timeout in seconds.
    """

    login: Optional[str]
    password: Optional[str]
    token: Optional[str]
    base: str = field(default="https://api.sweb.ru")
    timeout: int = field(default=30)


# ---------------------------------------------------------------------------
# Config file helpers
# ---------------------------------------------------------------------------


def _warn(msg: str) -> None:
    """Print a warning to stderr."""
    print(f"sweb-cli warning: {msg}", file=sys.stderr)


def _read_config_file() -> dict[str, Any]:
    """Load and return the config file as a dict, or {} on any error.

    If the file is readable by group/other, emit a stderr warning but continue.
    """
    path = config_file_path()
    if not path.exists():
        return {}

    try:
        file_stat = path.stat()
        mode = file_stat.st_mode
        # Warn if group-readable (0o040) or other-readable (0o004)
        if mode & (stat.S_IRGRP | stat.S_IROTH):
            _warn(
                f"Config file {path} is readable by group/others (mode "
                f"{oct(stat.S_IMODE(mode))}). "
                "Consider running: chmod 600 ~/.config/sweb-cli/config.json"
            )
    except OSError as exc:
        _warn(f"Could not stat config file {path}: {exc}")
        return {}

    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        _warn(f"Could not read config file {path}: {exc}")
        return {}

    if not isinstance(data, dict):
        _warn(f"Config file {path} must contain a JSON object, ignoring.")
        return {}

    return data


# ---------------------------------------------------------------------------
# load_config — public entry point
# ---------------------------------------------------------------------------


def load_config(args: argparse.Namespace) -> Config:
    """Resolve credentials following precedence: CLI flags > env > config file.

    Returns a Config dataclass.  Does NOT validate completeness — the caller
    (cli.py / individual commands) decides whether login/password are required.
    """
    cfg = _read_config_file()

    # ---- base & timeout from config file (lowest priority) ----
    base: str = str(cfg.get("base", "https://api.sweb.ru"))
    timeout: int = int(cfg.get("timeout", 30))

    # ---- credentials: start from config file ----
    login: Optional[str] = str(cfg["login"]) if cfg.get("login") else None
    password: Optional[str] = str(cfg["password"]) if cfg.get("password") else None
    token: Optional[str] = str(cfg["token"]) if cfg.get("token") else None

    # ---- override with env vars ----
    env_login = os.environ.get("SWEB_LOGIN")
    env_password = os.environ.get("SWEB_PASSWORD")
    env_token = os.environ.get("SWEB_TOKEN")

    if env_login:
        login = env_login
    if env_password:
        password = env_password
    if env_token:
        token = env_token

    # ---- override with CLI flags (highest priority) ----
    # argparse.Namespace may not have these attributes if not added to the parser yet;
    # use getattr with None default to stay robust.
    cli_login: Optional[str] = getattr(args, "login", None)
    cli_password: Optional[str] = getattr(args, "password", None)
    cli_token: Optional[str] = getattr(args, "token", None)
    cli_base: Optional[str] = getattr(args, "base", None)
    cli_timeout: Optional[int] = getattr(args, "timeout", None)

    if cli_login:
        login = cli_login
    if cli_password:
        password = cli_password
    if cli_token:
        token = cli_token
    if cli_base:
        base = cli_base
    if cli_timeout is not None:
        timeout = int(cli_timeout)

    return Config(
        login=login,
        password=password,
        token=token,
        base=base,
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# Token cache
# ---------------------------------------------------------------------------


def read_cached_token(login: str) -> Optional[str]:
    """Return the cached bearer token if it belongs to *login*, else None.

    Never raises — returns None on any read/parse/permission error.
    """
    path = token_cache_path()
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None

    if not isinstance(data, dict):
        return None

    cached_login = data.get("login")
    cached_token = data.get("token")

    if cached_login != login:
        # Token belongs to a different account — do not return it.
        return None

    if not isinstance(cached_token, str) or not cached_token:
        return None

    return cached_token


def write_cached_token(login: str, token: str) -> None:
    """Write *token* and *login* to the token cache file with perms 0600.

    Creates parent directories as needed (mode 0700).
    Raises ConfigError on write failure.
    """
    path = token_cache_path()
    parent = path.parent

    try:
        # Create config dir with 0700 if it doesn't exist.
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as exc:
        raise ConfigError(f"Cannot create config directory {parent}: {exc}") from exc

    payload = json.dumps({"login": login, "token": token}, ensure_ascii=False)

    try:
        # Write to a temp file first, then rename (atomic on same filesystem).
        tmp_path = path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            fh.write(payload)
        # Secure the temp file before rename — prevents race where another
        # process reads the world-readable file in the brief window.
        os.chmod(tmp_path, 0o600)
        tmp_path.rename(path)
    except OSError as exc:
        raise ConfigError(f"Cannot write token cache {path}: {exc}") from exc

    # Ensure perms even if file already existed (rename preserves our chmod above,
    # but be explicit for existing-file updates on some platforms).
    try:
        os.chmod(path, 0o600)
    except OSError as exc:
        # Non-fatal: token is written; just warn.
        _warn(f"Could not set 0600 on {path}: {exc}")


def cached_token_login() -> Optional[str]:
    """Return the login the cached token belongs to, or None if no cache."""
    try:
        with token_cache_path().open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    login = data.get("login")
    return login if isinstance(login, str) and login else None


def delete_cached_token() -> bool:
    """Delete the token cache file. Returns True if a file was removed."""
    path = token_cache_path()
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise ConfigError(f"Cannot delete token cache {path}: {exc}") from exc


def write_config(updates: dict[str, Any]) -> None:
    """Merge ``updates`` into the config file (0600), creating it if needed.

    Only non-secret settings belong here (login, base, timeout). Passwords and
    tokens are NEVER written to the config file. Atomic write via temp + rename.
    """
    if "password" in updates or "token" in updates:
        raise ConfigError("write_config refuses to persist password/token to config.json")

    path = config_file_path()
    parent = path.parent
    try:
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as exc:
        raise ConfigError(f"Cannot create config directory {parent}: {exc}") from exc

    current = _read_config_file()
    current.update(updates)
    payload = json.dumps(current, ensure_ascii=False, indent=2)

    try:
        tmp_path = path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            fh.write(payload)
        os.chmod(tmp_path, 0o600)
        tmp_path.rename(path)
        os.chmod(path, 0o600)
    except OSError as exc:
        raise ConfigError(f"Cannot write config file {path}: {exc}") from exc


def remove_config_keys(keys: list[str]) -> None:
    """Remove ``keys`` from the config file if present (no-op if file absent)."""
    path = config_file_path()
    if not path.exists():
        return
    current = _read_config_file()
    changed = False
    for k in keys:
        if k in current:
            del current[k]
            changed = True
    if not changed:
        return
    payload = json.dumps(current, ensure_ascii=False, indent=2)
    try:
        tmp_path = path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            fh.write(payload)
        os.chmod(tmp_path, 0o600)
        tmp_path.rename(path)
        os.chmod(path, 0o600)
    except OSError as exc:
        raise ConfigError(f"Cannot write config file {path}: {exc}") from exc
