# sweb-cli — Architecture & Builder Contract

> **Status:** Binding contract. All builder agents implement against this document.
> **Version:** 1.0 — 2026-06-19
> **Tool:** `sweb` — CLI for SpaceWeb (sweb.ru) personal account via JSON-RPC 2.0 API

---

## 1. Package Layout

All paths are relative to the repo root `tools/sweb-cli/`.

```
tools/sweb-cli/
├── pyproject.toml
├── README.md
├── .gitignore
├── sweb_cli/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── config.py
│   ├── client.py
│   ├── errors.py
│   └── commands/
│       ├── __init__.py
│       ├── domains.py
│       └── raw.py
└── tests/
    ├── __init__.py
    ├── test_client.py
    ├── test_domains.py
    └── test_cli.py
```

### Constraints

- **Zero runtime deps** — stdlib only (`urllib.request`, `urllib.error`, `json`, `argparse`, `os`, `pathlib`, `random`, `string`, `datetime`).
- Python `>=3.10` (match/case, dataclasses available; use `json` for config, not TOML).
- Dev extras only: `pytest>=7`, `ruff`, `mypy`.

---

## 2. pyproject.toml (exact spec)

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.backends.legacy:build"

[project]
name = "sweb-cli"
version = "0.1.0"
description = "CLI for SpaceWeb (sweb.ru) JSON-RPC API"
requires-python = ">=3.10"
dependencies = []

[project.optional-dependencies]
dev = ["pytest>=7", "ruff>=0.4", "mypy>=1.8"]

[project.scripts]
sweb = "sweb_cli.__main__:main"

[tool.ruff]
line-length = 100
target-version = "py310"

[tool.mypy]
python_version = "3.10"
strict = true
```

---

## 3. API Facts (source of truth for builders)

- **Base URL:** `https://api.sweb.ru`
- **Protocol:** JSON-RPC 2.0 over HTTPS POST
- **Request body:**
  ```json
  {"jsonrpc": "2.0", "method": "<method>", "params": {}, "id": "<unique-string>"}
  ```
- **Success response:** `{"jsonrpc": "2.0", "id": "...", "result": <any>}`
- **Error response:** `{"jsonrpc": "2.0", "id": "...", "error": {"code": <int>, "message": "<str>"}}`
- **Auth endpoint:** `POST https://api.sweb.ru/notAuthorized/`
  - method: `getToken`, params: `{"login": "...", "password": "..."}`
  - result: bearer token string (opaque, ~30-day lifetime)
- **Authorized endpoint:** `POST https://api.sweb.ru/<section>/` (trailing slash)
  - Header: `Authorization: Bearer <token>`
  - Header: `Content-Type: application/json; charset=utf-8`
  - Header: `Accept: application/json`
- **Request ID format:** `<YYYYMMDDHHmmss>.<10-random-alphanum>` (e.g. `20260619154301.aB3xYz9wQp`)
- **Auth error detection:** JSON-RPC error codes in range `-32099..-32000` that contain "auth", "token", "unauthorized", or "login" in message (case-insensitive), OR HTTP 401.

### Known sections and methods

| Section        | Method    | Params              | Notes                              |
|----------------|-----------|---------------------|------------------------------------|
| `notAuthorized`| `getToken`| `{login, password}` | Returns token string               |
| `domains`      | `index`   | `{}`                | List all account domains           |
| `domains`      | `move`    | `{domain: str}`     | Initiate domain transfer           |
| `domains_dns`  | (any)     | passthrough         | DNS records; methods undocumented  |
| `pay`          | `index`   | `{}`                | Balance/payment info               |
| others         | (any)     | passthrough         | VPS, hosting, mail, SSL, etc.      |

---

## 4. errors.py

```python
class SwebError(Exception):
    """Base exception for all sweb-cli errors."""

class AuthError(SwebError):
    """Authentication failure: bad credentials, expired or missing token."""

class ApiError(SwebError):
    """SpaceWeb API returned a JSON-RPC error."""
    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message

class ConfigError(SwebError):
    """Missing or invalid configuration."""
```

**Exit code mapping (enforced in cli.py):**

| Exception              | Exit code |
|------------------------|-----------|
| `ApiError`             | 1         |
| `AuthError`            | 2         |
| `ConfigError`          | 3         |
| `argparse` usage error | 3         |
| Success                | 0         |

---

## 5. config.py

### Config dataclass

```python
from dataclasses import dataclass
from typing import Optional

@dataclass
class Config:
    login: Optional[str]
    password: Optional[str]
    token: Optional[str]          # pre-supplied bearer token; skip getToken if set
    base: str = "https://api.sweb.ru"
    timeout: int = 30
```

### Credential resolution precedence

1. **CLI flags:** `--login`, `--password`, `--token` (passed as `args` namespace)
2. **Environment variables:** `SWEB_LOGIN`, `SWEB_PASSWORD`, `SWEB_TOKEN`
3. **Config file:** `~/.config/sweb-cli/config.json`

   ```json
   {
     "login": "user@example.com",
     "password": "<pw>",
     "base": "https://api.sweb.ru",
     "timeout": 30
   }
   ```
   (Replace `<pw>` with actual value; never commit this file.)

   Config file must have perms `0600`; if readable by others, emit a stderr warning but continue.

### Token cache

- File: `~/.config/sweb-cli/token.json`
- Format:
  ```json
  {"login": "user@example.com", "token": "<opaque-token-string>"}
  ```
- Perms: `0600` (set on write via `os.chmod`).
- **Never** store the account password in the token cache file.

### Public functions

```python
def load_config(args: argparse.Namespace) -> Config:
    """
    Resolve credentials following precedence: CLI > env > config file.
    Returns a Config dataclass. Does NOT validate completeness (caller decides
    whether login/password are required based on command).
    """

def read_cached_token(login: str) -> Optional[str]:
    """
    Return cached token if it belongs to `login`, else None.
    Returns None on any read/parse error (never raises).
    """

def write_cached_token(login: str, token: str) -> None:
    """
    Write token + login to ~/.config/sweb-cli/token.json with perms 0600.
    Creates parent directories as needed (mode 0700).
    Raises ConfigError on write failure.
    """

def config_file_path() -> pathlib.Path:
    """~/.config/sweb-cli/config.json"""

def token_cache_path() -> pathlib.Path:
    """~/.config/sweb-cli/token.json"""
```

---

## 6. client.py

### Request ID generation

```python
def make_id() -> str:
    """
    Generate a request ID in format YYYYMMDDHHmmss.XXXXXXXXXX
    where X is 10 random alphanumeric chars.
    Example: "20260619154301.aB3xYz9wQp"
    """
    from datetime import datetime, timezone
    import random, string
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    rnd = "".join(random.choices(string.ascii_letters + string.digits, k=10))
    return f"{ts}.{rnd}"
```

### SwebClient class

```python
import json
import urllib.request
import urllib.error
from typing import Any, Optional
from .errors import AuthError, ApiError
from .config import read_cached_token, write_cached_token

class SwebClient:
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
        self._token = token      # working token (may be pre-supplied or obtained)
        self.base = base.rstrip("/")
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Internal HTTP layer
    # ------------------------------------------------------------------

    def _post(self, section: str, method: str, params: dict[str, Any]) -> Any:
        """
        POST a JSON-RPC request to https://api.sweb.ru/<section>/.
        Adds Authorization header if self._token is set.
        Returns the `result` field on success.
        Raises ApiError on JSON-RPC error response.
        Raises AuthError if the API error looks auth-related or HTTP 401.
        Raises ApiError for unexpected HTTP errors.
        """
        url = f"{self.base}/{section}/"
        body = json.dumps({
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
            "id": make_id(),
        }).encode("utf-8")

        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise AuthError("HTTP 401 — token rejected or expired") from exc
            raise ApiError(-1, f"HTTP {exc.code}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise ApiError(-1, f"Network error: {exc.reason}") from exc

        data: dict[str, Any] = json.loads(raw.decode("utf-8"))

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
        """
        Obtain a new bearer token via notAuthorized/getToken.
        Requires self.login and self.password to be set (raises AuthError if not).
        Caches token to disk keyed by login.
        Updates self._token.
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
                "notAuthorized", "getToken",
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
        """
        Make an authorized JSON-RPC call to <section>/<method>.
        Token resolution order:
          1. self._token (pre-supplied or previously obtained)
          2. Disk cache (keyed by login)
          3. Fresh getToken() (requires login + password)
        On AuthError, refresh token once and retry. Raises AuthError on second failure.
        """
        if params is None:
            params = {}

        if not self._token and self.login:
            cached = read_cached_token(self.login)
            if cached:
                self._token = cached

        if not self._token:
            self.get_token()

        try:
            return self._post(section, method, params)
        except AuthError:
            # Token expired — refresh and retry once
            self.get_token()
            return self._post(section, method, params)
```

### Auth error detection helper

```python
def _is_auth_error(code: int, message: str) -> bool:
    """
    Return True if the JSON-RPC error looks like an authentication failure.
    Heuristic: codes in server-error range, or auth keywords in message.
    """
    AUTH_KEYWORDS = ("auth", "unauthorized", "login", "forbidden")
    msg_lower = message.lower()
    if any(kw in msg_lower for kw in AUTH_KEYWORDS):
        return True
    # JSON-RPC server-error range is -32099 to -32000
    if -32099 <= code <= -32000:
        return True
    return False
```

---

## 7. commands/domains.py

Subcommand structure under `sweb domains`:

```
sweb domains list
sweb domains info <domain>
sweb domains move <domain>
sweb domains dns <domain> [<method>] [--param k=v ...]
```

### Register function signature

```python
def register(subparsers: argparse._SubParsersAction, client_factory) -> None:
    """
    Register the 'domains' subparser and all its sub-subcommands.
    client_factory: callable() -> SwebClient (created lazily at dispatch time).
    """
```

### Handler signatures

```python
def cmd_domains_list(client: SwebClient, args: argparse.Namespace) -> Any:
    """
    client.call("domains", "index", {})
    Returns the full result list.
    """

def cmd_domains_info(client: SwebClient, args: argparse.Namespace) -> Any:
    """
    args.domain: str
    Calls domains/index, filters result list for entry where
    result[i]["domain"] == args.domain (case-insensitive).
    Raises ApiError(-1, "Domain not found: <name>") if no match.
    Returns the single matching entry dict.
    """

def cmd_domains_move(client: SwebClient, args: argparse.Namespace) -> Any:
    """
    args.domain: str
    client.call("domains", "move", {"domain": args.domain})
    Returns result as-is.
    """

def cmd_domains_dns(client: SwebClient, args: argparse.Namespace) -> Any:
    """
    args.domain: str
    args.dns_method: str (default "index" — best-effort; exact methods undocumented)
    args.param: list[str]  (["key=value", ...])
    Parses --param pairs into a dict, adds {"domain": args.domain}.
    Calls client.call("domains_dns", args.dns_method, params).
    NOTE: domains_dns methods are not publicly documented. This is a best-effort
    passthrough. Use 'sweb call domains_dns <method>' for full control.
    """
```

### `--param` parsing (shared utility, also used by raw.py)

```python
def parse_params(param_list: list[str]) -> dict[str, Any]:
    """
    Parse ["key=value", ...] into a dict.
    Value coercion order:
      1. Try json.loads(value) -> preserves int, float, bool, null, object, array
      2. Fallback: raw string
    Raises ConfigError on malformed "key=value" (no '=' separator).
    """
```

---

## 8. commands/raw.py

Generic escape hatch: `sweb call <section> <method> [--param k=v ...] [--params-json '{...}']`

```python
def register(subparsers: argparse._SubParsersAction, client_factory) -> None:
    """Register the 'call' subparser."""

def cmd_raw_call(client: SwebClient, args: argparse.Namespace) -> Any:
    """
    args.section: str
    args.method: str
    args.param: list[str]   (["key=value", ...]; parsed via parse_params())
    args.params_json: str | None  (raw JSON object string; merged OVER --param values)

    Build params: start with parse_params(args.param), then if args.params_json,
    parse it as JSON and update (merge). Pass to client.call(section, method, params).
    Returns result as-is.
    """
```

---

## 9. cli.py / __main__.py

### Global flags (added to root ArgumentParser)

| Flag         | Type           | Default                  | Description                              |
|--------------|----------------|--------------------------|------------------------------------------|
| `--json`     | bool           | True (default on)        | Output JSON to stdout. Alias: `-j`       |
| `--table`    | bool           | False                    | Human-readable table/text output         |
| `--quiet`    | bool           | False                    | Suppress non-error output                |
| `--login`    | str            | None                     | SpaceWeb login (email)                   |
| `--password` | str            | None                     | SpaceWeb account credential              |
| `--token`    | str            | None                     | Bearer token (skip getToken)             |
| `--base`     | str            | `https://api.sweb.ru`    | API base URL                             |
| `--timeout`  | int            | 30                       | HTTP timeout (seconds)                   |
| `--verbose`  | bool           | False                    | Log HTTP request/response to stderr      |

**Output contract:**

- **Default mode (JSON, no flag needed):** Print `json.dumps(result, ensure_ascii=False, indent=2)` to **stdout**. Agents parse stdout.
- **`--table` mode:** Human-friendly text/table to stdout (implementation-defined per command).
- **`--quiet` mode:** No stdout output; exit code only.
- **On any error:** Print `json.dumps({"error": str(exc)}, ensure_ascii=False)` to **stderr**. Exit with the mapped code. **Never** mix error output into stdout.
- **`--verbose`:** Print each request URL + method + params to stderr before the call; print response summary after.

### Root parser structure

```
sweb [global flags] <command> [subcommand] [args]

Commands:
  domains   Domain management
  call      Generic JSON-RPC passthrough
```

### cli.py public functions

```python
def build_parser() -> argparse.ArgumentParser:
    """Build and return the fully wired ArgumentParser."""

def main() -> None:
    """Entry point. Parse args, build config + client, dispatch, print result, exit."""
```

### Dispatch flow in main()

```python
def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if not hasattr(args, "func"):
        parser.print_help()
        sys.exit(3)

    try:
        config = load_config(args)
        client = SwebClient(
            login=config.login,
            password=config.password,
            token=config.token,
            base=config.base,
            timeout=config.timeout,
        )
        result = args.func(client, args)
        if not args.quiet:
            if args.table:
                print_table(result)    # implementation-defined per command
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

def _print_error(msg: str) -> None:
    print(json.dumps({"error": msg}, ensure_ascii=False), file=sys.stderr)
```

### __main__.py

```python
from sweb_cli.cli import main

if __name__ == "__main__":
    main()
```

---

## 10. sweb_cli/__init__.py

```python
__version__ = "0.1.0"
```

---

## 11. tests/

All tests use `pytest`. HTTP calls are mocked via `monkeypatch` — **no real network calls**.

### tests/test_client.py

- `test_get_token_success`: mock `urllib.request.urlopen` to return `{"jsonrpc":"2.0","id":"x","result":"tok123"}`. Assert `client._token == "tok123"`.
- `test_get_token_missing_credentials`: assert `AuthError` when login/password are None.
- `test_call_auto_refreshes_token`: first call raises `AuthError`, second returns result. Assert `get_token` was called and result returned.
- `test_api_error_raised`: mock returns `{"error":{"code":-1,"message":"bad"}}`. Assert `ApiError` raised.
- `test_auth_error_from_http_401`: mock HTTP 401. Assert `AuthError`.
- `test_make_id_format`: assert `make_id()` matches `r"\d{14}\.[A-Za-z0-9]{10}"`.

### tests/test_domains.py

- `test_domains_list`: mock client.call returns list. Assert result is the list.
- `test_domains_info_found`: mock returns multi-entry list; assert correct entry returned.
- `test_domains_info_not_found`: assert `ApiError` with "not found" message.
- `test_domains_move`: assert `client.call` called with `("domains","move",{"domain":"example.com"})`.
- `test_parse_params_int`: `parse_params(["count=5"])` -> `{"count": 5}`.
- `test_parse_params_string_fallback`: `parse_params(["name=foo.com"])` -> `{"name": "foo.com"}`.
- `test_parse_params_json_value`: `parse_params(['arr=["a","b"]'])` -> `{"arr": ["a","b"]}`.

### tests/test_cli.py

- `test_domains_list_json_output`: invoke `main()` with `["domains","list"]` via `capsys`; assert stdout is valid JSON list.
- `test_error_goes_to_stderr`: when `ApiError` raised, assert stderr has `{"error": ...}` and exit code is 1.
- `test_auth_error_exit_code_2`: assert exit 2 on `AuthError`.
- `test_call_passthrough`: `["call","domains","index"]` -> dispatches correctly.

---

## 12. .gitignore

```
.venv/
__pycache__/
*.pyc
*.pyo
*.egg-info/
dist/
build/
~/.config/sweb-cli/
.mypy_cache/
.ruff_cache/
.pytest_cache/
```

---

## 13. Agent Usage

### Auth via environment variables (recommended for agents)

```bash
export SWEB_LOGIN="your@email.com"
export SWEB_PASSWORD="<pw>"     # replace with actual value; never commit
# OR use a pre-obtained bearer token (skips credential exchange entirely):
export SWEB_TOKEN="<tok>"       # replace with actual token value
```

### Example agent commands

```bash
# List all domains — returns JSON array
sweb domains list

# Get info on a specific domain
sweb domains info example.com

# Initiate domain transfer
sweb domains move example.com

# Query DNS records (best-effort; method name may vary)
sweb domains dns example.com index

# Get account balance
sweb call pay index

# Generic passthrough — explore any section
sweb call domains index
sweb call hosting index
sweb call vps index --param id=12345

# Pass complex params as JSON
sweb call domains_dns index --params-json '{"domain":"example.com","type":"A"}'

# Use a pre-obtained bearer token directly (no credential exchange needed)
sweb --token "<tok>" domains list
```

### JSON output contract

- **stdout:** Always valid JSON on success (default mode). Parse with `json.loads(process.stdout)`.
- **stderr:** `{"error": "<message>"}` on any failure.
- **Exit codes:** `0` success, `1` API error, `2` auth error, `3` usage/config error.
- Agents: do NOT pass `--table`; the default JSON output is agent-friendly.

### Token caching behavior

On first call with login+credential, a bearer token is fetched and cached to
`~/.config/sweb-cli/token.json` (perms 0600, never committed). Subsequent calls
reuse the cached token. On auth failure (expired token), the client auto-refreshes
once and retries — transparent to callers.

---

## 14. Key Design Decisions

| Decision              | Choice                                                      | Rationale                                              |
|-----------------------|-------------------------------------------------------------|--------------------------------------------------------|
| Default output format | JSON — no flag needed; `--table` is opt-in for humans       | Agents are first-class consumers of stdout             |
| Auth precedence       | CLI flags > env vars > config file > token disk cache       | Explicit overrides implicit; env vars are agent-safe   |
| HTTP library          | `urllib.request` (stdlib only)                              | Zero runtime deps; installable anywhere                |
| DNS / undocumented    | Best-effort passthrough to `domains_dns` section            | Methods not public; `sweb call` covers all unknowns    |
| Token refresh         | Auto-retry once on `AuthError` inside `call()`              | Transparent to callers; handles 30-day expiry silently |
| Error output channel  | Always to stderr as JSON; stdout stays clean                | Enables reliable pipe: `sweb ... | jq .`               |
