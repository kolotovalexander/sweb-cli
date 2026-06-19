"""tests/test_client.py — Unit tests for SwebClient and make_id().

All HTTP is intercepted by monkeypatching SwebClient._raw_post.
No real network calls are made.
"""

from __future__ import annotations

import re
import urllib.error
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from sweb_cli.client import SwebClient, _is_auth_error, make_id
from sweb_cli.errors import ApiError, AuthError

from .conftest import (
    FAKE_BEARER,
    FAKE_CRED,
    FAKE_LOGIN,
    jsonrpc_error,
    jsonrpc_success,
    make_client,
)


# ---------------------------------------------------------------------------
# make_id
# ---------------------------------------------------------------------------


def test_make_id_format() -> None:
    """make_id() must match YYYYMMDDHHmmss.XXXXXXXXXX (14 digits, dot, 10 alnum)."""
    result = make_id()
    assert re.fullmatch(r"\d{14}\.[A-Za-z0-9]{10}", result), repr(result)


def test_make_id_unique() -> None:
    """Two consecutive calls should almost never produce the same ID."""
    ids = {make_id() for _ in range(20)}
    assert len(ids) > 1, "make_id() produced duplicate IDs — not random enough"


# ---------------------------------------------------------------------------
# _is_auth_error
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "code, message, expected",
    [
        (-32001, "some server error", True),   # in server-error range
        (-32099, "irrelevant", True),           # boundary of range
        (-32000, "irrelevant", True),           # boundary of range
        (-1, "Unauthorized access", True),      # keyword hit
        (-1, "invalid login", True),            # keyword hit
        (-1, "AUTH failed", True),              # case-insensitive
        (-1, "token expired", True),            # keyword hit
        (-1, "forbidden resource", True),       # keyword hit
        (-1, "bad request", False),             # not an auth error
        (400, "validation failed", False),      # unrelated code + message
        (-1, "unexpected error", False),        # no keywords, not in range
    ],
)
def test_is_auth_error(code: int, message: str, expected: bool) -> None:
    assert _is_auth_error(code, message) is expected


# ---------------------------------------------------------------------------
# get_token
# ---------------------------------------------------------------------------


def test_get_token_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_token() stores the received bearer in self._token and on disk."""
    c = make_client()
    raw_response = jsonrpc_success("tok123")
    mock = MagicMock(return_value=raw_response)
    monkeypatch.setattr(c, "_raw_post", mock)

    # Stub out write_cached_token so we don't touch the real filesystem.
    with patch("sweb_cli.client.write_cached_token") as wct:
        result = c.get_token()

    assert result == "tok123"
    assert c._token == "tok123"
    wct.assert_called_once_with(FAKE_LOGIN, "tok123")


def test_get_token_missing_login() -> None:
    """get_token() raises AuthError when login is None."""
    c = SwebClient(login=None, password=FAKE_CRED)
    with pytest.raises(AuthError, match="Login and password are required"):
        c.get_token()


def test_get_token_missing_password() -> None:
    """get_token() raises AuthError when password is None."""
    c = SwebClient(login=FAKE_LOGIN, password=None)
    with pytest.raises(AuthError, match="Login and password are required"):
        c.get_token()


def test_get_token_missing_both_credentials() -> None:
    """get_token() raises AuthError when both login and password are None."""
    c = SwebClient(login=None, password=None)
    with pytest.raises(AuthError):
        c.get_token()


def test_get_token_clears_auth_header_during_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """During get_token(), _raw_post must NOT receive an Authorization header."""
    c = make_client(bearer="stale-bearer")
    captured_headers: list[dict[str, str]] = []

    def capture(_url: str, _payload: bytes, headers: dict[str, str]) -> dict[str, Any]:
        captured_headers.append(dict(headers))
        return jsonrpc_success("new-bearer")

    monkeypatch.setattr(c, "_raw_post", capture)
    with patch("sweb_cli.client.write_cached_token"):
        c.get_token()

    assert "Authorization" not in captured_headers[0], (
        "get_token() must not send the old Authorization header while fetching a new one"
    )


def test_get_token_restores_token_on_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If getToken fails, self._token is restored to its previous value."""
    c = make_client(bearer="old-bearer")
    monkeypatch.setattr(
        c, "_raw_post", MagicMock(return_value=jsonrpc_error(-1, "bad request"))
    )

    with pytest.raises(ApiError):
        c.get_token()

    assert c._token == "old-bearer"


# ---------------------------------------------------------------------------
# _post / _raw_post plumbing
# ---------------------------------------------------------------------------


def test_post_adds_bearer_header(monkeypatch: pytest.MonkeyPatch) -> None:
    """_post() must include Authorization: Bearer <token> when token is set."""
    c = make_client(bearer=FAKE_BEARER)
    captured: list[dict[str, str]] = []

    def capture(_url: str, _payload: bytes, headers: dict[str, str]) -> dict[str, Any]:
        captured.append(dict(headers))
        return jsonrpc_success("ok")

    monkeypatch.setattr(c, "_raw_post", capture)
    c._post("domains", "index", {})

    assert captured[0].get("Authorization") == f"Bearer {FAKE_BEARER}"


def test_post_no_bearer_when_token_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """_post() must NOT include Authorization header when _token is None."""
    c = SwebClient()  # no login, no token
    captured: list[dict[str, str]] = []

    def capture(_url: str, _payload: bytes, headers: dict[str, str]) -> dict[str, Any]:
        captured.append(dict(headers))
        return jsonrpc_success("ok")

    monkeypatch.setattr(c, "_raw_post", capture)
    c._post("notAuthorized", "getToken", {"login": "x", "password": "y"})

    assert "Authorization" not in captured[0]


def test_post_correct_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """_post() must POST to <base>/<section>/ (trailing slash)."""
    c = make_client(bearer=FAKE_BEARER)
    captured_urls: list[str] = []

    def capture(url: str, _payload: bytes, _headers: dict[str, str]) -> dict[str, Any]:
        captured_urls.append(url)
        return jsonrpc_success([])

    monkeypatch.setattr(c, "_raw_post", capture)
    c._post("domains", "index", {})

    assert captured_urls == ["https://api.sweb.ru/domains/"]


def test_post_raises_api_error_on_jsonrpc_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_post() raises ApiError when response contains an 'error' key."""
    c = make_client(bearer=FAKE_BEARER)
    monkeypatch.setattr(
        c, "_raw_post", MagicMock(return_value=jsonrpc_error(-1, "bad request"))
    )

    with pytest.raises(ApiError) as exc_info:
        c._post("domains", "index", {})

    assert exc_info.value.code == -1
    assert "bad request" in exc_info.value.message


def test_post_raises_auth_error_on_auth_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_post() raises AuthError when error message contains an auth keyword."""
    c = make_client(bearer=FAKE_BEARER)
    monkeypatch.setattr(
        c,
        "_raw_post",
        MagicMock(return_value=jsonrpc_error(-1, "Unauthorized: login required")),
    )

    with pytest.raises(AuthError):
        c._post("domains", "index", {})


def test_post_raises_auth_error_on_server_range_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_post() raises AuthError when error code is in -32099..-32000 range."""
    c = make_client(bearer=FAKE_BEARER)
    monkeypatch.setattr(
        c,
        "_raw_post",
        MagicMock(return_value=jsonrpc_error(-32050, "session expired")),
    )

    with pytest.raises(AuthError):
        c._post("domains", "index", {})


# ---------------------------------------------------------------------------
# _raw_post: HTTP-level error handling
# ---------------------------------------------------------------------------


def test_auth_error_from_http_401(monkeypatch: pytest.MonkeyPatch) -> None:
    """_raw_post() raises AuthError on HTTP 401."""
    c = make_client(bearer=FAKE_BEARER)
    http_err = urllib.error.HTTPError(
        url="https://api.sweb.ru/domains/",
        code=401,
        msg="Unauthorized",
        hdrs=None,  # type: ignore[arg-type]
        fp=None,
    )

    def raise_401(*_a: Any, **_kw: Any) -> None:
        raise http_err

    # Patch urllib.request.urlopen so _raw_post's actual urllib path is hit.
    monkeypatch.setattr("urllib.request.urlopen", raise_401)

    with pytest.raises(AuthError, match="401"):
        c._raw_post("https://api.sweb.ru/domains/", b"{}", {})


def test_api_error_from_http_500(monkeypatch: pytest.MonkeyPatch) -> None:
    """_raw_post() raises ApiError on any non-401 HTTP error."""
    c = make_client(bearer=FAKE_BEARER)
    http_err = urllib.error.HTTPError(
        url="https://api.sweb.ru/domains/",
        code=500,
        msg="Internal Server Error",
        hdrs=None,  # type: ignore[arg-type]
        fp=None,
    )

    def raise_500(*_a: Any, **_kw: Any) -> None:
        raise http_err

    monkeypatch.setattr("urllib.request.urlopen", raise_500)

    with pytest.raises(ApiError) as exc_info:
        c._raw_post("https://api.sweb.ru/domains/", b"{}", {})

    assert "500" in str(exc_info.value)


def test_api_error_from_network_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """_raw_post() raises ApiError on URLError (network unreachable, DNS, etc.)."""
    c = make_client(bearer=FAKE_BEARER)

    def raise_url_err(*_a: Any, **_kw: Any) -> None:
        raise urllib.error.URLError("Name or service not known")

    monkeypatch.setattr("urllib.request.urlopen", raise_url_err)

    with pytest.raises(ApiError, match="Network error"):
        c._raw_post("https://api.sweb.ru/domains/", b"{}", {})


# ---------------------------------------------------------------------------
# call() — token resolution and auto-refresh
# ---------------------------------------------------------------------------


def test_call_uses_pre_supplied_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """call() uses self._token when already set — no getToken call."""
    c = make_client(bearer=FAKE_BEARER)
    domains = [{"domain": "a.test", "status": "active"}]
    monkeypatch.setattr(
        c, "_raw_post", MagicMock(return_value=jsonrpc_success(domains))
    )

    with patch("sweb_cli.client.write_cached_token") as wct:
        result = c.call("domains", "index")

    assert result == domains
    wct.assert_not_called()   # no new token fetch


def test_call_uses_disk_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """call() loads token from disk cache when self._token is None."""
    c = make_client()  # no bearer
    domains = [{"domain": "b.test"}]

    with (
        patch("sweb_cli.client.read_cached_token", return_value=FAKE_BEARER) as rct,
        patch("sweb_cli.client.write_cached_token"),
    ):
        monkeypatch.setattr(
            c, "_raw_post", MagicMock(return_value=jsonrpc_success(domains))
        )
        result = c.call("domains", "index")

    rct.assert_called_once_with(FAKE_LOGIN)
    assert result == domains
    assert c._token == FAKE_BEARER


def test_call_fetches_token_when_no_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """call() calls get_token() when self._token is None and cache miss."""
    c = make_client()  # no bearer; cache will miss
    domains_result = [{"domain": "c.test"}]

    responses = iter([
        jsonrpc_success("fresh-bearer"),   # getToken call
        jsonrpc_success(domains_result),   # actual call
    ])

    monkeypatch.setattr(c, "_raw_post", MagicMock(side_effect=responses))

    with (
        patch("sweb_cli.client.read_cached_token", return_value=None),
        patch("sweb_cli.client.write_cached_token"),
    ):
        result = c.call("domains", "index")

    assert result == domains_result
    assert c._token == "fresh-bearer"


def test_call_auto_refreshes_token_on_auth_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """call() refreshes the token once on AuthError then retries the original call."""
    c = make_client(bearer="expired-bearer")
    domains_result = [{"domain": "d.test"}]

    # First _post: auth error (expired). Second: fresh token. Third: success.
    side_effects: list[Any] = [
        jsonrpc_error(-32001, "session expired"),    # triggers AuthError in _post
        jsonrpc_success("refreshed-bearer"),         # getToken
        jsonrpc_success(domains_result),             # retry
    ]
    monkeypatch.setattr(
        c, "_raw_post", MagicMock(side_effect=side_effects)
    )

    with patch("sweb_cli.client.write_cached_token"):
        result = c.call("domains", "index")

    assert result == domains_result
    assert c._token == "refreshed-bearer"


def test_call_propagates_second_auth_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """call() propagates AuthError if retry also fails (no infinite loop)."""
    c = make_client(bearer="bearer1")

    # First: auth error. Second: getToken returns new bearer. Third: auth error again.
    side_effects: list[Any] = [
        jsonrpc_error(-32001, "expired"),   # first call → AuthError
        jsonrpc_success("bearer2"),          # getToken succeeds
        jsonrpc_error(-32002, "expired2"),   # retry → AuthError again
    ]
    monkeypatch.setattr(
        c, "_raw_post", MagicMock(side_effect=side_effects)
    )

    with (
        patch("sweb_cli.client.write_cached_token"),
        pytest.raises(AuthError),
    ):
        c.call("domains", "index")


def test_call_default_params_is_empty_dict(monkeypatch: pytest.MonkeyPatch) -> None:
    """call() with no params arg passes {} to the API."""
    c = make_client(bearer=FAKE_BEARER)
    captured: list[bytes] = []

    import json

    def capture(_url: str, payload: bytes, _headers: dict[str, str]) -> dict[str, Any]:
        captured.append(payload)
        return jsonrpc_success([])

    monkeypatch.setattr(c, "_raw_post", capture)
    c.call("pay", "index")

    body = json.loads(captured[0])
    assert body["params"] == {}
    assert body["method"] == "index"


def test_api_error_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-auth JSON-RPC error propagates as ApiError with correct code+message."""
    c = make_client(bearer=FAKE_BEARER)
    monkeypatch.setattr(
        c,
        "_raw_post",
        MagicMock(return_value=jsonrpc_error(-1, "bad")),
    )

    with pytest.raises(ApiError) as exc_info:
        c.call("domains", "index")

    assert exc_info.value.code == -1
    assert exc_info.value.message == "bad"
    assert "[-1] bad" in str(exc_info.value)
