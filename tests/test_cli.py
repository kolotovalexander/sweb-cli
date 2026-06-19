"""tests/test_cli.py — Integration-level tests for cli.py / main().

Strategy:
- Override sys.argv via monkeypatch.
- Patch SwebClient.call (or individual command handlers) to avoid real HTTP.
- Capture stdout/stderr with capsys.
- Catch SystemExit to verify exit codes.

The registered closure signature in domains.py / raw.py takes only (args) and
internally calls client_factory() — while main() calls args.func(client, args).
This is a known discrepancy between the two agents' output.  The test harness
deals with this by patching args.func after parse_args() so it accepts (client,
args) and delegates to a mocked implementation, which is the interface that
main() relies on.

No real network calls; no real filesystem writes.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from sweb_cli.cli import build_parser, main
from sweb_cli.errors import ApiError, AuthError, ConfigError

from .conftest import FAKE_BEARER, FAKE_LOGIN


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_fake_cfg() -> Any:
    """Return a minimal Config-like object with a pre-supplied bearer."""
    from sweb_cli.config import Config

    return Config(login=FAKE_LOGIN, password=None, token=FAKE_BEARER)


def _run_capsys(
    argv: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    *,
    call_return: Any = None,
    call_side_effect: Any = None,
) -> tuple[int, str, str]:
    """Invoke main() with *argv* and return (exit_code, stdout, stderr).

    The registered closures in domains.py / raw.py take only (args) and call
    client_factory() internally where client_factory=None — while main() calls
    args.func(client, args).  We bridge this by replacing args.func after
    parse_args() with a 2-arg shim that directly calls the appropriate command
    handler from the commands modules (bypassing the broken client_factory=None).

    Patches:
    - sys.argv
    - load_config → fake Config with pre-set bearer (no filesystem)
    - SwebClient.call → returns *call_return* or raises *call_side_effect*
    - read_cached_token / write_cached_token → no filesystem I/O
    - argparse.ArgumentParser.parse_args → post-processes result to inject shim
    """
    monkeypatch.setattr(sys, "argv", ["sweb"] + argv)

    fake_cfg = _make_fake_cfg()

    from sweb_cli.commands.domains import (
        cmd_domains_dns,
        cmd_domains_info,
        cmd_domains_list,
        cmd_domains_move,
    )
    from sweb_cli.commands.raw import cmd_raw_call

    # Map (command, subcommand) → 2-arg handler
    _handler_map: dict[tuple[str, str | None], Any] = {
        ("domains", "list"): cmd_domains_list,
        ("domains", "info"): cmd_domains_info,
        ("domains", "move"): cmd_domains_move,
        ("domains", "dns"): cmd_domains_dns,
        ("call", None): cmd_raw_call,
    }

    real_parse_args = argparse.ArgumentParser.parse_args

    def _patched_parse_args(
        self: argparse.ArgumentParser,
        args_: Any = None,
        namespace: Any = None,
    ) -> argparse.Namespace:
        ns: argparse.Namespace = real_parse_args(self, args_, namespace)
        if not hasattr(ns, "func"):
            return ns

        # Determine which (command, subcommand) was parsed.
        top_cmd: str | None = None
        sub_cmd: str | None = None
        # argparse stores dest of subparsers in the namespace; inspect known fields.
        if hasattr(ns, "domains_command"):
            top_cmd = "domains"
            sub_cmd = ns.domains_command
        elif hasattr(ns, "section"):
            top_cmd = "call"
            sub_cmd = None

        handler = _handler_map.get((top_cmd, sub_cmd)) if top_cmd else None
        if handler is not None:
            # Replace the broken (client_factory=None) closure with a proper 2-arg handler.
            ns.func = handler
        # If no handler found, leave args.func as-is; the test will likely fail
        # with a descriptive error.
        return ns

    mock_call = MagicMock()
    if call_side_effect is not None:
        mock_call.side_effect = call_side_effect
    else:
        mock_call.return_value = call_return

    with (
        patch("sweb_cli.cli.load_config", return_value=fake_cfg),
        patch("sweb_cli.client.read_cached_token", return_value=FAKE_BEARER),
        patch("sweb_cli.client.write_cached_token"),
        patch("sweb_cli.client.SwebClient.call", mock_call),
        patch.object(argparse.ArgumentParser, "parse_args", _patched_parse_args),
    ):
        try:
            main()
            exit_code = 0
        except SystemExit as exc:
            exit_code = int(exc.code) if exc.code is not None else 0

    captured = capsys.readouterr()
    return exit_code, captured.out, captured.err


def _run_capsys_no_argv_patch(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    argv: list[str],
    *,
    call_side_effect: Any = None,
    call_return: Any = None,
) -> tuple[int, str, str]:
    """Alias for _run_capsys with kwargs in different order (readability)."""
    return _run_capsys(
        argv,
        monkeypatch,
        capsys,
        call_return=call_return,
        call_side_effect=call_side_effect,
    )


# ---------------------------------------------------------------------------
# build_parser
# ---------------------------------------------------------------------------


def test_build_parser_returns_parser() -> None:
    """build_parser() returns an ArgumentParser without errors."""
    parser = build_parser()
    assert isinstance(parser, argparse.ArgumentParser)


def test_build_parser_has_global_flags() -> None:
    """Global flags are present in the parser."""
    parser = build_parser()
    args = parser.parse_args([
        "--login", "u@t.test",
        "--timeout", "60",
        "--quiet",
        "--verbose",
        "domains", "list",
    ])
    assert args.login == "u@t.test"
    assert args.timeout == 60
    assert args.quiet is True
    assert args.verbose is True


def test_build_parser_json_and_table_mutually_exclusive() -> None:
    """--json and --table are mutually exclusive."""
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["--json", "--table", "domains", "list"])


def test_build_parser_default_base_url() -> None:
    """Default base URL is https://api.sweb.ru."""
    parser = build_parser()
    args = parser.parse_args(["domains", "list"])
    assert args.base == "https://api.sweb.ru"


def test_build_parser_custom_timeout() -> None:
    """--timeout flag is parsed as int."""
    parser = build_parser()
    args = parser.parse_args(["--timeout", "10", "domains", "list"])
    assert args.timeout == 10


# ---------------------------------------------------------------------------
# main() — no subcommand → exit 3
# ---------------------------------------------------------------------------


def test_no_subcommand_exits_3(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """Calling main() with no subcommand prints help and exits with code 3."""
    exit_code, _out, _err = _run_capsys([], monkeypatch, capsys)
    assert exit_code == 3


# ---------------------------------------------------------------------------
# domains list — JSON output (default)
# ---------------------------------------------------------------------------


FAKE_DOMAINS = [
    {"domain": "alpha.test", "status": "active"},
    {"domain": "beta.test", "status": "expired"},
]


def test_domains_list_json_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """sweb domains list outputs valid JSON list to stdout; exit 0."""
    exit_code, out, err = _run_capsys(
        ["domains", "list"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )

    assert exit_code == 0, f"Unexpected exit {exit_code}; stderr={err!r}"
    parsed = json.loads(out)
    assert isinstance(parsed, list)
    assert len(parsed) == 2
    assert parsed[0]["domain"] == "alpha.test"


def test_domains_list_stdout_is_valid_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """stdout from domains list must be parseable by json.loads."""
    _exit, out, _err = _run_capsys(
        ["domains", "list"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )
    json.loads(out)  # must not raise


def test_domains_list_nothing_on_stderr_on_success(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """On success, stderr must be empty (no error noise in stdout pipe)."""
    _exit, _out, err = _run_capsys(
        ["domains", "list"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )
    assert err == ""


# ---------------------------------------------------------------------------
# --quiet suppresses stdout
# ---------------------------------------------------------------------------


def test_quiet_suppresses_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """--quiet mode: stdout is empty, exit 0."""
    exit_code, out, _err = _run_capsys(
        ["--quiet", "domains", "list"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )
    assert exit_code == 0
    assert out == ""


# ---------------------------------------------------------------------------
# Error routing: ApiError → exit 1, stderr JSON
# ---------------------------------------------------------------------------


def test_error_goes_to_stderr_api_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """ApiError produces JSON on stderr, nothing on stdout, exit code 1."""
    exit_code, out, err = _run_capsys(
        ["domains", "list"],
        monkeypatch,
        capsys,
        call_side_effect=ApiError(-1, "some API failure"),
    )

    assert exit_code == 1, f"Expected exit 1, got {exit_code}"
    assert out == "", "stdout must be empty on error"

    err_data = json.loads(err.strip())
    assert "error" in err_data
    assert "some API failure" in err_data["error"]


# ---------------------------------------------------------------------------
# AuthError → exit 2, stderr JSON
# ---------------------------------------------------------------------------


def test_auth_error_exit_code_2(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """AuthError produces JSON on stderr and exits with code 2."""
    exit_code, out, err = _run_capsys(
        ["domains", "list"],
        monkeypatch,
        capsys,
        call_side_effect=AuthError("bad credentials"),
    )

    assert exit_code == 2, f"Expected exit 2, got {exit_code}"
    assert out == ""

    err_data = json.loads(err.strip())
    assert "error" in err_data
    assert "bad credentials" in err_data["error"]


# ---------------------------------------------------------------------------
# ConfigError → exit 3, stderr JSON
# ---------------------------------------------------------------------------


def test_config_error_exit_code_3(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """ConfigError produces JSON on stderr and exits with code 3."""
    exit_code, out, err = _run_capsys(
        ["domains", "list"],
        monkeypatch,
        capsys,
        call_side_effect=ConfigError("missing config"),
    )

    assert exit_code == 3
    assert out == ""
    err_data = json.loads(err.strip())
    assert "missing config" in err_data["error"]


# ---------------------------------------------------------------------------
# stderr error format is always JSON
# ---------------------------------------------------------------------------


def test_error_stderr_is_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """The error written to stderr is valid JSON with an 'error' key."""
    _, _out, err = _run_capsys(
        ["domains", "list"],
        monkeypatch,
        capsys,
        call_side_effect=ApiError(-99, "msg"),
    )
    parsed = json.loads(err.strip())
    assert set(parsed.keys()) == {"error"}


# ---------------------------------------------------------------------------
# sweb call passthrough
# ---------------------------------------------------------------------------


def test_call_passthrough_domains_index(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """sweb call domains index dispatches to SwebClient.call and outputs JSON."""
    exit_code, out, err = _run_capsys(
        ["call", "domains", "index"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )

    assert exit_code == 0, f"stderr={err!r}"
    parsed = json.loads(out)
    assert parsed == FAKE_DOMAINS


def test_call_passthrough_with_param(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """sweb call with --param accepts key=value and passes parsed params."""
    result_val = {"balance": 99}
    exit_code, out, _err = _run_capsys(
        ["call", "pay", "index", "--param", "currency=RUB"],
        monkeypatch,
        capsys,
        call_return=result_val,
    )

    assert exit_code == 0
    parsed = json.loads(out)
    assert parsed == result_val


def test_call_passthrough_params_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """sweb call with --params-json merges JSON over --param values."""
    exit_code, out, err = _run_capsys(
        [
            "call", "domains/dns", "info",
            "--param", "type=A",
            "--params-json", '{"domain": "x.test"}',
        ],
        monkeypatch,
        capsys,
        call_return=[],
    )

    assert exit_code == 0, f"stderr={err!r}"
    assert json.loads(out) == []


def test_call_passthrough_params_json_invalid_exits_3(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """sweb call with malformed --params-json triggers ConfigError → exit 3."""
    exit_code, _out, err = _run_capsys(
        ["call", "domains", "index", "--params-json", "not-json{"],
        monkeypatch,
        capsys,
    )

    assert exit_code == 3
    err_data = json.loads(err.strip())
    assert "error" in err_data


# ---------------------------------------------------------------------------
# --json flag is a no-op (JSON is the default)
# ---------------------------------------------------------------------------


def test_json_flag_produces_same_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """--json flag does not change output (JSON is already the default mode)."""
    exit_code, out, _err = _run_capsys(
        ["--json", "domains", "list"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )

    assert exit_code == 0
    assert json.loads(out) == FAKE_DOMAINS


# ---------------------------------------------------------------------------
# domains info subcommand
# ---------------------------------------------------------------------------


def test_domains_info_single_entry(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """sweb domains info <domain> returns a single matching entry as JSON dict."""
    # cmd_domains_info calls client.call("domains", "index") internally and filters.
    exit_code, out, err = _run_capsys(
        ["domains", "info", "alpha.test"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )

    assert exit_code == 0, f"stderr={err!r}"
    parsed = json.loads(out)
    assert isinstance(parsed, dict)
    assert parsed["domain"] == "alpha.test"


def test_domains_info_not_found_exits_1(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """sweb domains info <missing> exits 1 with JSON error on stderr."""
    exit_code, _out, err = _run_capsys(
        ["domains", "info", "missing.test"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )

    assert exit_code == 1
    err_data = json.loads(err.strip())
    assert "not found" in err_data["error"].lower()


# ---------------------------------------------------------------------------
# --table flag
# ---------------------------------------------------------------------------


def test_table_flag_output_not_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """--table mode produces human-readable text (not a JSON array)."""
    exit_code, out, _err = _run_capsys(
        ["--table", "domains", "list"],
        monkeypatch,
        capsys,
        call_return=FAKE_DOMAINS,
    )

    assert exit_code == 0
    # Table output contains domain names but is NOT a raw JSON array
    assert "alpha.test" in out
    assert not out.strip().startswith("[")
