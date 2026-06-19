"""SwebClient — JSON-RPC 2.0 client for SpaceWeb (sweb.ru) API.

Zero runtime deps: uses stdlib urllib.request only.
"""

from __future__ import annotations

import json
import random
import string
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Optional

from sweb_cli.errors import ApiError, AuthError
from sweb_cli.config import read_cached_token, write_cached_token


# ---------------------------------------------------------------------------
# Helper: request ID
# ---------------------------------------------------------------------------


def make_id() -> str:
    """Generate a request ID in format YYYYMMDDHHmmss.XXXXXXXXXX.

    X is 10 random alphanumeric characters.
    Example: "20260619154301.aB3xYz9wQp"
    """
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    rnd = "".join(random.choices(string.ascii_letters + string.digits, k=10))
    return f"{ts}.{rnd}"


# ---------------------------------------------------------------------------
# Helper: auth error detection
# ---------------------------------------------------------------------------

_AUTH_KEYWORDS = ("auth", "unauthorized", "login", "forbidden", "token")


def _is_auth_error(code: int, message: str) -> bool:
    """Return True if the JSON-RPC error looks like an authentication failure.

    Heuristic:
    - Any of the auth keywords appear in the message (case-insensitive), OR
    - The error code falls in the JSON-RPC server-error range -32099..-32000.
    """
    msg_lower = message.lower()
    if any(kw in msg_lower for kw in _AUTH_KEYWORDS):
        return True
    # JSON-RPC server-error range
    if -32099 <= code <= -32000:
        return True
    return False


# ---------------------------------------------------------------------------
# SwebClient
# ---------------------------------------------------------------------------


class SwebClient:
    """Client for the SpaceWeb JSON-RPC 2.0 API.

    Usage::

        client = SwebClient(login="user@example.com", password="secret")
        domains = client.call("domains", "index")

    Token resolution order inside :meth:`call`:
    1. ``self._token`` (pre-supplied or previously obtained).
    2. Disk cache at ``~/.config/sweb-cli/token.json`` (keyed by login).
    3. Fresh :meth:`get_token` (requires *login* + *password*).

    On :class:`~sweb_cli.errors.AuthError`, the token is refreshed once and the
    call is retried.  A second :class:`~sweb_cli.errors.AuthError` propagates to
    the caller.
    """

    def __init__(
        self,
        login: Optional[str] = None,
        password: Optional[str] = None,
        token: Optional[str] = None,
        base: str = "https://api.sweb.ru",
        timeout: int = 30,
    ) -> None:
        self.login = login
        self.password = password
        self._token: Optional[str] = token
        self.base = base.rstrip("/")
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Internal HTTP layer (overridable for testing)
    # ------------------------------------------------------------------

    def _raw_post(
        self,
        url: str,
        payload: bytes,
        headers: dict[str, str],
    ) -> dict[str, Any]:
        """Send an HTTPS POST and return the parsed JSON response dict.

        This is the single point of network I/O.  Tests monkeypatch this
        method to avoid real network calls.

        Raises:
            AuthError: On HTTP 401.
            ApiError:  On any other HTTP error or network failure.
        """
        req = urllib.request.Request(
            url, data=payload, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw: bytes = resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise AuthError("HTTP 401 — token rejected or expired") from exc
            raise ApiError(-1, f"HTTP {exc.code}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise ApiError(-1, f"Network error: {exc.reason}") from exc

        return json.loads(raw.decode("utf-8"))  # type: ignore[no-any-return]

    # ------------------------------------------------------------------
    # JSON-RPC dispatch
    # ------------------------------------------------------------------

    def _post(
        self,
        section: str,
        method: str,
        params: dict[str, Any],
    ) -> Any:
        """POST a JSON-RPC 2.0 request to ``<base>/<section>/``.

        Adds ``Authorization: Bearer <token>`` header when ``self._token`` is set.

        Returns:
            The ``result`` field from a successful JSON-RPC response.

        Raises:
            AuthError: If the API returns an auth-related error or HTTP 401.
            ApiError:  If the API returns any other JSON-RPC error, or on HTTP/
                       network failures.
        """
        url = f"{self.base}/{section}/"
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": params,
                "id": make_id(),
            }
        ).encode("utf-8")

        headers: dict[str, str] = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        data = self._raw_post(url, body, headers)

        if "error" in data:
            err = data["error"]
            code: int = err.get("code", -1)
            msg: str = err.get("message", "unknown error")
            if _is_auth_error(code, msg):
                raise AuthError(msg)
            raise ApiError(code, msg)

        return data["result"]

    # ------------------------------------------------------------------
    # Token management
    # ------------------------------------------------------------------

    def get_token(self) -> str:
        """Obtain a new bearer token via ``notAuthorized/getToken``.

        Requires ``self.login`` and ``self.password`` to be set.
        On success, updates ``self._token`` and writes the token to the disk
        cache (``~/.config/sweb-cli/token.json``) keyed by login.

        Returns:
            The bearer token string.

        Raises:
            AuthError: If login or password is missing, or if the API call fails.
        """
        if not self.login or not self.password:
            raise AuthError(
                "Login and password are required to obtain a token. "
                "Set SWEB_LOGIN / SWEB_PASSWORD or use --login / --password."
            )

        # Temporarily clear token so _post does not send Authorization header
        old_token = self._token
        self._token = None
        try:
            token: str = self._post(
                "notAuthorized",
                "getToken",
                {"login": self.login, "password": self.password},
            )
        except Exception:
            self._token = old_token
            raise

        self._token = token
        if self.login:
            write_cached_token(self.login, token)
        return token

    # ------------------------------------------------------------------
    # Public call interface
    # ------------------------------------------------------------------

    def call(
        self,
        section: str,
        method: str,
        params: Optional[dict[str, Any]] = None,
    ) -> Any:
        """Make an authorized JSON-RPC call to ``<section>/<method>``.

        Token resolution order:

        1. ``self._token`` (pre-supplied or previously obtained in this session).
        2. Disk cache at ``~/.config/sweb-cli/token.json``, keyed by login.
        3. Fresh :meth:`get_token` (requires *login* + *password*).

        On :class:`~sweb_cli.errors.AuthError`, refreshes the token once via
        :meth:`get_token` and retries the call.  A second
        :class:`~sweb_cli.errors.AuthError` propagates to the caller.

        Args:
            section: API section name, e.g. ``"domains"``, ``"pay"``.
            method:  JSON-RPC method name, e.g. ``"index"``, ``"move"``.
            params:  Parameters dict.  Defaults to ``{}``.

        Returns:
            The ``result`` field of the JSON-RPC response (any JSON-serialisable
            type).

        Raises:
            AuthError: Credentials missing or token refresh failed.
            ApiError:  API returned a non-auth JSON-RPC error.
        """
        if params is None:
            params = {}

        # Resolve token from disk cache if not already in memory
        if not self._token and self.login:
            cached = read_cached_token(self.login)
            if cached:
                self._token = cached

        # If still no token, fetch one (requires login + password)
        if not self._token:
            self.get_token()

        try:
            return self._post(section, method, params)
        except AuthError:
            # Token expired — refresh once and retry
            self.get_token()
            return self._post(section, method, params)
