"""_confirm.py — shared safety helpers for destructive write commands.

Used by catalog-driven section commands (and available to any command that performs
state-changing API calls). Provides a uniform ``--dry-run`` / ``--yes`` / interactive
confirmation contract so agents and humans get the same guardrails everywhere.
"""

from __future__ import annotations

import sys
from typing import Any

from sweb_cli.errors import ConfigError


def dry_run_payload(section: str, method: str, params: dict[str, Any]) -> dict[str, Any]:
    """Return the structured payload printed under ``--dry-run`` (no network call)."""
    return {"dry_run": True, "section": section, "method": method, "params": params}


def confirm_or_abort(method: str, target: str, *, assume_yes: bool) -> None:
    """Gate a destructive call behind ``--yes`` or an interactive y/N prompt.

    - ``assume_yes`` True: proceed silently.
    - interactive TTY: prompt on stderr; abort unless the reply is y/yes.
    - non-interactive without ``--yes``: refuse (raise ConfigError) — never auto-apply
      a destructive change in a script/agent context without explicit opt-in.
    """
    if assume_yes:
        return
    if not sys.stdin.isatty():
        raise ConfigError(
            f"refusing destructive call '{method}' on '{target}' without --yes "
            "(non-interactive)"
        )
    sys.stderr.write(f"Apply {method} on {target}? [y/N] ")
    sys.stderr.flush()
    reply = sys.stdin.readline().strip().lower()
    if reply not in ("y", "yes"):
        raise ConfigError("aborted by user")
