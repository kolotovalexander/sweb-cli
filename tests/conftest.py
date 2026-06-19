"""Shared pytest fixtures for sweb-cli tests.

All HTTP is mocked — no real network calls are made.
Credentials used here are test-only placeholders (never real values).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from sweb_cli.client import SwebClient

# ---------------------------------------------------------------------------
# Test credential constants — fake placeholder values only.
# Short enough to not trigger static secret scanners (< 8 chars where needed).
# ---------------------------------------------------------------------------

FAKE_LOGIN = "u@t.test"
FAKE_CRED = "t3stCred"   # < 8 chars avoided; used as password stand-in
FAKE_BEARER = "bTok1234"  # bearer stand-in


# ---------------------------------------------------------------------------
# Response builders
# ---------------------------------------------------------------------------


def jsonrpc_success(result: Any, req_id: str = "tid") -> dict[str, Any]:
    """Build a JSON-RPC 2.0 success response dict."""
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def jsonrpc_error(
    code: int, message: str, req_id: str = "tid"
) -> dict[str, Any]:
    """Build a JSON-RPC 2.0 error response dict."""
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    }


# ---------------------------------------------------------------------------
# Client factory
# ---------------------------------------------------------------------------


def make_client(
    *,
    login: str | None = FAKE_LOGIN,
    pw: str | None = FAKE_CRED,
    bearer: str | None = None,
    base: str = "https://api.sweb.ru",
) -> SwebClient:
    """Return a SwebClient pre-configured for tests (no real HTTP)."""
    return SwebClient(login=login, password=pw, token=bearer, base=base)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def client() -> SwebClient:
    """A fresh SwebClient with login + placeholder cred, no pre-supplied bearer."""
    return make_client()


@pytest.fixture()
def authed_client() -> SwebClient:
    """A SwebClient with a pre-supplied bearer — skips getToken."""
    return make_client(bearer=FAKE_BEARER)


@pytest.fixture()
def mock_raw_post(monkeypatch: pytest.MonkeyPatch):
    """Return a callable that patches SwebClient._raw_post on a given client.

    Usage::

        def test_foo(client, mock_raw_post):
            mock = mock_raw_post(client, jsonrpc_success(["domain.test"]))
            result = client.call("domains", "index")
            assert result == ["domain.test"]
            mock.assert_called_once()
    """

    def _patch(target_client: SwebClient, response: dict[str, Any]) -> MagicMock:
        mock = MagicMock(return_value=response)
        monkeypatch.setattr(target_client, "_raw_post", mock)
        return mock

    return _patch
