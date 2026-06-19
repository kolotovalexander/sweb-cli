"""tests/test_domains.py — Unit tests for commands/domains.py.

Tests cover:
- cmd_domains_list, cmd_domains_info, cmd_domains_move, cmd_domains_dns
- parse_params() coercion rules

All client calls are mocked via unittest.mock — no network activity.
"""

from __future__ import annotations

import argparse
from typing import Any
from unittest.mock import MagicMock

import pytest

from sweb_cli.commands.domains import (
    cmd_domains_dns,
    cmd_domains_info,
    cmd_domains_list,
    cmd_domains_move,
    parse_params,
)
from sweb_cli.errors import ApiError, ConfigError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _args(**kwargs: Any) -> argparse.Namespace:
    """Build a minimal argparse.Namespace for use in handler tests."""
    return argparse.Namespace(**kwargs)


def _mock_client(call_return: Any = None) -> MagicMock:
    """Return a MagicMock SwebClient whose .call() returns *call_return*."""
    c = MagicMock()
    c.call.return_value = call_return
    return c


# ---------------------------------------------------------------------------
# parse_params
# ---------------------------------------------------------------------------


def test_parse_params_empty() -> None:
    """Empty list produces empty dict."""
    assert parse_params([]) == {}


def test_parse_params_int() -> None:
    """Integer-valued param is coerced to int via json.loads."""
    result = parse_params(["count=5"])
    assert result == {"count": 5}
    assert isinstance(result["count"], int)


def test_parse_params_float() -> None:
    """Float-valued param is coerced to float."""
    result = parse_params(["ratio=1.5"])
    assert result == {"ratio": 1.5}


def test_parse_params_bool_true() -> None:
    """JSON true is coerced to bool True."""
    result = parse_params(["active=true"])
    assert result == {"active": True}
    assert isinstance(result["active"], bool)


def test_parse_params_bool_false() -> None:
    """JSON false is coerced to bool False."""
    result = parse_params(["active=false"])
    assert result == {"active": False}


def test_parse_params_null() -> None:
    """JSON null is coerced to None."""
    result = parse_params(["val=null"])
    assert result == {"val": None}


def test_parse_params_string_fallback() -> None:
    """Non-JSON string is kept as a raw string."""
    result = parse_params(["name=foo.com"])
    assert result == {"name": "foo.com"}
    assert isinstance(result["name"], str)


def test_parse_params_json_value_array() -> None:
    """JSON array value is parsed as a Python list."""
    result = parse_params(['arr=["a","b"]'])
    assert result == {"arr": ["a", "b"]}


def test_parse_params_json_value_object() -> None:
    """JSON object value is parsed as a Python dict."""
    result = parse_params(['extra={"k": 1}'])
    assert result == {"extra": {"k": 1}}


def test_parse_params_multiple() -> None:
    """Multiple params are all included."""
    result = parse_params(["a=1", "b=hello", "c=true"])
    assert result == {"a": 1, "b": "hello", "c": True}


def test_parse_params_value_with_equals() -> None:
    """Value containing '=' is kept as-is (partition on first '=' only)."""
    result = parse_params(["url=a=b"])
    assert result == {"url": "a=b"}


def test_parse_params_malformed_raises_config_error() -> None:
    """Entry without '=' raises ConfigError."""
    with pytest.raises(ConfigError, match="key=value"):
        parse_params(["badentry"])


# ---------------------------------------------------------------------------
# cmd_domains_list
# ---------------------------------------------------------------------------


def test_domains_list_returns_full_result() -> None:
    """cmd_domains_list calls domains/index and returns result as-is."""
    domains = [{"domain": "alpha.test", "status": "active"}]
    c = _mock_client(domains)
    args = _args()

    result = cmd_domains_list(c, args)

    c.call.assert_called_once_with("domains", "index", {})
    assert result is domains


def test_domains_list_empty() -> None:
    """cmd_domains_list returns empty list when account has no domains."""
    c = _mock_client([])
    result = cmd_domains_list(c, _args())
    assert result == []


# ---------------------------------------------------------------------------
# cmd_domains_info
# ---------------------------------------------------------------------------


DOMAIN_LIST = [
    {"domain": "alpha.test", "status": "active", "expires": "2027-01-01"},
    {"domain": "beta.test", "status": "expired", "expires": "2024-01-01"},
    {"domain": "gamma.test", "status": "active", "expires": "2028-06-15"},
]


def test_domains_info_found() -> None:
    """cmd_domains_info returns the matching entry by domain name."""
    c = _mock_client(DOMAIN_LIST)
    args = _args(domain="beta.test")

    result = cmd_domains_info(c, args)

    assert result == {"domain": "beta.test", "status": "expired", "expires": "2024-01-01"}


def test_domains_info_case_insensitive() -> None:
    """Domain lookup is case-insensitive."""
    c = _mock_client(DOMAIN_LIST)
    args = _args(domain="ALPHA.TEST")

    result = cmd_domains_info(c, args)

    assert result["domain"] == "alpha.test"


def test_domains_info_not_found() -> None:
    """cmd_domains_info raises ApiError(-1, 'Domain not found: ...') when absent."""
    c = _mock_client(DOMAIN_LIST)
    args = _args(domain="missing.test")

    with pytest.raises(ApiError) as exc_info:
        cmd_domains_info(c, args)

    assert exc_info.value.code == -1
    assert "not found" in exc_info.value.message.lower()
    assert "missing.test" in exc_info.value.message


def test_domains_info_calls_domains_index() -> None:
    """cmd_domains_info always calls domains/index with empty params."""
    c = _mock_client(DOMAIN_LIST)
    args = _args(domain="gamma.test")

    cmd_domains_info(c, args)

    c.call.assert_called_once_with("domains", "index", {})


def test_domains_info_empty_list_raises() -> None:
    """cmd_domains_info raises ApiError on empty domain list."""
    c = _mock_client([])
    args = _args(domain="any.test")

    with pytest.raises(ApiError, match="not found"):
        cmd_domains_info(c, args)


# ---------------------------------------------------------------------------
# cmd_domains_move
# ---------------------------------------------------------------------------


def test_domains_move_calls_correct_method() -> None:
    """cmd_domains_move calls domains/move with the correct domain param."""
    move_result = {"status": "transfer_initiated"}
    c = _mock_client(move_result)
    args = _args(domain="example.test")

    result = cmd_domains_move(c, args)

    c.call.assert_called_once_with("domains", "move", {"domain": "example.test"})
    assert result is move_result


def test_domains_move_returns_result_as_is() -> None:
    """cmd_domains_move passes through whatever the API returns."""
    api_result = {"transfer_code": "XY1234", "status": "pending"}
    c = _mock_client(api_result)

    result = cmd_domains_move(c, _args(domain="move.test"))

    assert result == api_result


# ---------------------------------------------------------------------------
# cmd_domains_dns
# ---------------------------------------------------------------------------


def test_domains_dns_default_method() -> None:
    """cmd_domains_dns defaults to 'index' method when dns_method is not given."""
    c = _mock_client([{"type": "A", "value": "1.2.3.4"}])
    args = _args(domain="dns.test", dns_method="index", param=[])

    cmd_domains_dns(c, args)

    c.call.assert_called_once_with("domains_dns", "index", {"domain": "dns.test"})


def test_domains_dns_custom_method() -> None:
    """cmd_domains_dns uses the specified dns_method."""
    c = _mock_client({"ok": True})
    args = _args(domain="dns.test", dns_method="addRecord", param=[])

    cmd_domains_dns(c, args)

    c.call.assert_called_once_with(
        "domains_dns", "addRecord", {"domain": "dns.test"}
    )


def test_domains_dns_with_params() -> None:
    """cmd_domains_dns merges --param values with the domain param."""
    c = _mock_client({"ok": True})
    args = _args(
        domain="dns.test",
        dns_method="index",
        param=["type=A", "ttl=300"],
    )

    cmd_domains_dns(c, args)

    c.call.assert_called_once_with(
        "domains_dns",
        "index",
        {"type": "A", "ttl": 300, "domain": "dns.test"},
    )


def test_domains_dns_domain_overrides_param_domain() -> None:
    """If --param includes 'domain', args.domain wins (set after parse_params)."""
    c = _mock_client({})
    args = _args(
        domain="real.test",
        dns_method="index",
        param=["domain=other.test"],
    )

    cmd_domains_dns(c, args)

    # args.domain should overwrite whatever parse_params produced for "domain"
    _, _, passed_params = c.call.call_args.args
    assert passed_params["domain"] == "real.test"
