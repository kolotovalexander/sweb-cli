# sweb-cli

Command-line interface for the [SpaceWeb (sweb.ru)](https://sweb.ru) personal account API.
Communicates over JSON-RPC 2.0 (HTTPS POST) with zero runtime dependencies — stdlib only.

Requires Python 3.10+.

> **Unofficial community tool.** Not affiliated with or endorsed by SpaceWeb. It calls
> the public API documented at [apidoc.sweb.ru](https://apidoc.sweb.ru). Use at your own
> risk; destructive operations are guarded behind `--yes` / `--dry-run`.

Features: 28 API sections / ~275 methods from a bundled offline catalog, typed commands
for domains / DNS / mail / databases / SSL / VPS / billing, an offline discovery layer
(`sweb sections` / `methods` / `describe`), a generic catalog-validated `call`, and a
credential lifecycle (`sweb auth login/status/logout`). JSON output by default, sensible
exit codes — friendly to both humans and automation.

---

## Install

### Option A — One-liner via pipx (recommended)

Installs `sweb` on PATH, isolated, no clone needed. Re-run to upgrade.

```bash
pipx install git+https://github.com/kolotovalexander/sweb-cli
```

First-run flow:

```bash
sweb auth login    # one-time credential setup — see Auth below
sweb domains list  # no env vars needed from this point on
```

### Option B — Clone + install script

```bash
git clone https://github.com/kolotovalexander/sweb-cli
cd sweb-cli
bash scripts/install-global.sh   # pipx, with `pip install --user` fallback
```

### Option C — Editable venv (for development)

```bash
git clone https://github.com/kolotovalexander/sweb-cli
cd sweb-cli
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q   # 234 offline tests
```

---

## Auth setup

sweb-cli never stores your account credential in plain text — it exchanges credentials
for a bearer token on first use and caches the token at `~/.config/sweb-cli/token.json`
(perms 0600, password never written there). Tokens have a 30-day lifetime and are
refreshed automatically on expiry.

### Recommended: `sweb auth login` (easy interactive setup)

Run once after global install:

```bash
sweb auth login           # prompts for login + password; caches token; persists login
sweb auth status          # verify: shows resolved login, cache state, active SWEB_* env vars
sweb auth status --check  # additionally verify the token with a live API call (pay/getBalance)
sweb auth logout          # delete the cached token
sweb auth logout --forget # also clear the saved login from config.json
```

`auth login` accepts `--login your@email.com` (else prompts) and reads the password via
`getpass` (or `SWEB_PASSWORD` env var). It caches the bearer token at
`~/.config/sweb-cli/token.json` (0600) and persists the login — not the password or token
— to `~/.config/sweb-cli/config.json`. After this, **subsequent calls need no env vars**.

`--no-save-login` skips persisting the login to config.json (token is still cached).

### Option 1 — Environment variables (recommended for agents and CI)

```bash
export SWEB_LOGIN=account@example.com
export SWEB_PASSWORD=YOUR_ACCOUNT_PASSWORD
```

### Option 2 — Pre-obtained bearer token (skips credential exchange entirely)

If you already have a bearer token from the SpaceWeb API:

```bash
export SWEB_TOKEN=YOUR_BEARER_TOKEN
```

Or pass it for a single call: `sweb --token YOUR_TOKEN domains list`

### Option 3 — Config file

Create `~/.config/sweb-cli/config.json` (must be chmod 600; the CLI warns if readable
by others):

```json
{
  "login": "account@example.com",
  "base": "https://api.sweb.ru",
  "timeout": 30
}
```

Store the credential in the config file only when you accept the security trade-off.
Optional keys: `base` and `timeout` (shown above with their defaults).

`sweb auth login` writes the login (not the password) to this file automatically.

### Credential precedence

CLI flags (`--login`, `--password`, `--token`) override env vars, which override the
config file. The disk token cache is consulted last and automatically — no user action
needed. `sweb auth login` populates both the config file (login) and the token cache.

---

## Output contract

| Mode | Stdout | Use case |
|------|--------|----------|
| Default (JSON) | `json.dumps(result, indent=2)` | Agents, pipes, `jq` |
| `--table` | Human-readable aligned table | Interactive terminal |
| `--quiet` | Nothing | Exit code only |

Errors always go to **stderr** as `{"error": "<message>"}`. Stdout stays clean for piping.

Exit codes:

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | API error (JSON-RPC error returned by the server) |
| 2 | Auth error (bad credentials, expired token that could not be refreshed) |
| 3 | Usage or config error (missing argument, bad `--param`, bad `--params-json`) |

---

## Command reference

### Typed section commands

Each top-level API section has a dedicated command group generated directly from the
bundled catalog. Subcommand names, `--<param>` flags, types, and help text all come from
the catalog — the CLI never drifts from the documented API.

#### Alias table

| Command | API section | Methods |
|---------|-------------|---------|
| `sweb pay` | `pay` | 10 |
| `sweb mail` | `vh/mail` | 37 |
| `sweb db` | `vh/hosting` | 14 |
| `sweb sites` | `sites` | 8 |
| `sweb ssl` | `vh/ssl` | 8 |
| `sweb backup` | `vh/backup` | 9 |
| `sweb cron` | `vh/cron` | 4 |
| `sweb persons` | `domains/persons` | 4 |
| `sweb bonus` | `domains/bonus` | 3 |
| `sweb tariff` | `tariff` | 2 |
| `sweb vps` | `vps` | 20 |

#### Generated flags

Every method subcommand gets typed `--<param>` flags whose names, types (`STRING`,
`INTEGER`, `BOOLEAN`, …), and help text come from the catalog:

```bash
sweb mail createMbox --domain example.ru --mbox info --password secret --yes
sweb db databaseGetList --page 1 --filter example.ru
sweb ssl index --orderField valid_to --orderDirect asc
```

Two escape-hatch flags are available on every method:

| Flag | Description |
|------|-------------|
| `--param key=value` | Extra parameter, JSON-decoded when possible. Repeatable. |
| `--params-json JSON` | Raw JSON object merged over `--param` values (wins on conflict). |

#### Read-only vs destructive methods

Methods are auto-classified by the verb tokens in their camelCase name:

- **Read-only** (first token is `get`, `index`, `is`, `list`, `download`, …) — run immediately, no confirmation needed.
- **Destructive** (any token matches `create`, `add`, `edit`, `remove`, `delete`, `set`, `buy`, `rename`, …) — require `--yes` or interactive confirmation. Use `--dry-run` to preview the JSON-RPC payload without making a network call.

```bash
# Read-only — runs immediately
sweb pay getBalance
sweb db databaseGetList
sweb mail getDomainsList
sweb ssl index

# Destructive — requires --yes (or interactive confirm)
sweb mail createMbox --domain example.ru --mbox info --password secret --yes
sweb mail dropMbox --domain example.ru --mbox old --yes

# --dry-run to preview payload without calling
sweb mail createMbox --domain example.ru --mbox info --password secret --dry-run
```

#### Relationship to other commands

- `sweb domains` and `sweb dns` are hand-written commands with richer argument ergonomics — prefer them for domain and DNS work.
- `sweb call <section> <method>` is the generic passthrough for any section not covered by a typed alias.
- When unsure of a method name or its parameters, use discovery first (`sweb methods <section>` / `sweb describe <section> <method>`).

---

### Discovery (offline, no credentials required)

The CLI ships with a bundled catalog of 28 API sections and ~275 methods scraped from
apidoc.sweb.ru. All three discovery commands are fully offline.

#### `sweb sections`

List all API sections in the bundled catalog.

```bash
sweb sections
sweb sections --table
```

Output: JSON array of `{section, titles, description, n_methods}` objects.

#### `sweb methods <section>`

List methods available in a given section. Section paths can be nested (e.g. `domains/dns`,
`vps/monitoring/checks`) — use `/` as the separator, not `_`.

```bash
sweb methods domains
sweb methods domains/dns
sweb methods pay
sweb methods vps
```

Output: JSON array of `{name, description}` objects.

#### `sweb describe <section> <method>`

Show the full method descriptor: parameters, types, response type, and example request.

```bash
sweb describe domains index
sweb describe domains/dns info
sweb describe pay index
```

Output: full method dict from the catalog (params list, response_type, example_request).

---

### Domain management

#### `sweb domains list`

List all domains on the account.

```bash
sweb domains list
```

Output: JSON array of domain objects.

```json
[
  {
    "domain": "example.com",
    "status": "active",
    "expiry": "2027-01-15"
  }
]
```

#### `sweb domains info <domain>`

Show details for a single domain. Performs a case-insensitive match against the full
domain list from the API.

```bash
sweb domains info example.com
```

Returns the matching domain object, or exits with code 1 and `{"error": "Domain not found: example.com"}` on stderr when no match is found.

#### `sweb domains move <domain>`

Initiate an outgoing domain transfer.

```bash
sweb domains move example.com
```

Returns the API result as-is.

---

### DNS record management

The `sweb dns` subcommands use the `domains/dns` API section. All write commands
(`set-*`) require `--yes` or prompt for confirmation on an interactive TTY; in
non-interactive mode (agent/CI) they refuse unless `--yes` is supplied.

#### `sweb dns list <domain>`

Fetch all current DNS zone records for a domain.

```bash
sweb dns list example.com
sweb dns list example.com --table   # aligned table view
```

Calls `domains/dns · info`. Output: JSON array of zone records.

#### `sweb dns export <domain>`

Download the raw zone file for a domain.

```bash
sweb dns export example.com
```

Calls `domains/dns · getFile`. Output: `{mimetype, content, name}`.

#### `sweb dns set-mx <domain> --priority P --value V [--subdomain S]`

Add, edit, or delete an MX record.

```bash
sweb dns set-mx example.com --priority 10 --value mail.example.com --yes
sweb dns set-mx example.com --priority 10 --value mail.example.com --action add --yes
sweb dns set-mx example.com --priority 10 --value mail.example.com --action delete --index 1 --yes
sweb dns set-mx example.com --priority 10 --value mail.example.com --dry-run
```

#### `sweb dns set-txt <domain> --value V [--subdomain S]`

Add, edit, or delete a TXT record.

```bash
sweb dns set-txt example.com --value "v=spf1 include:_spf.example.com ~all" --yes
sweb dns set-txt example.com --subdomain _dmarc --value "v=DMARC1; p=none" --action add --yes
sweb dns set-txt example.com --value "..." --dry-run
```

#### `sweb dns set-ns <domain> --value V [--subdomain S]`

Add, edit, or delete an NS record.

```bash
sweb dns set-ns example.com --value ns1.sweb.ru --yes
```

#### `sweb dns set-srv <domain> --priority P --ttl T --weight W --target TGT --service SVC --protocol PROTO --port PORT [--subdomain S]`

Add, edit, or delete an SRV record.

```bash
sweb dns set-srv example.com \
  --priority 10 --ttl 3600 --weight 20 --target sip.example.com \
  --service _sip --protocol _tcp --port 5060 --yes
```

#### `sweb dns set-main <domain> --type TYPE --value V [--name NAME] [--prefix PREFIX]`

Add, edit, or delete an A, AAAA, CNAME, or similar record.

```bash
sweb dns set-main example.com --type A --value 1.2.3.4 --yes
sweb dns set-main example.com --type CNAME --value target.example.com --prefix www --yes
sweb dns set-main example.com --type A --value 1.2.3.4 --dry-run
```

#### Shared flags for all `set-*` commands

| Flag | Default | Description |
|------|---------|-------------|
| `--action {edit,add,delete}` | `edit` | Operation type |
| `--index N` | `0` | Record index within the zone |
| `--yes` | off | Skip confirmation prompt (required in non-interactive/agent mode) |
| `--dry-run` | off | Print JSON-RPC payload without making any network call |

---

### Generic passthrough

#### `sweb call <section> <method> [--param key=value ...] [--params-json '{...}']`

Generic JSON-RPC passthrough. Section/method are validated against the bundled catalog
before the call is made. Use `--no-validate` to bypass for new or undocumented methods.

Section paths use `/` as the separator (e.g. `domains/dns`, `vps/monitoring/checks`).

```bash
# Account balance and payment info
sweb call pay index

# Equivalent to sweb domains list
sweb call domains index

# VPS list or a specific VPS
sweb call vps index
sweb call vps index --param id=12345

# Hosting info
sweb call hosting index

# Mail accounts
sweb call mail index

# DNS zone records (same as sweb dns list)
sweb call domains/dns info --param domain=example.com

# --param values are JSON-decoded when possible (int, bool, array, object)
sweb call cron index --param enabled=true --param limit=10

# Pass a full JSON object — merged OVER any --param values (wins on conflict)
sweb call domains/dns info --params-json '{"domain":"example.com"}'

# Bypass catalog validation for a new/undocumented method
sweb call new/section newMethod --no-validate
```

---

## Global flags

| Flag | Default | Description |
|------|---------|-------------|
| `--json` / `-j` | on (default) | JSON output to stdout; no-op when already default |
| `--table` | off | Human-readable table output |
| `--quiet` | off | Suppress stdout; exit code only |
| `--login` | — | SpaceWeb login (email) |
| `--password` | — | SpaceWeb account credential |
| `--token` | — | Bearer token (skips credential exchange) |
| `--base` | `https://api.sweb.ru` | API base URL |
| `--timeout` | `30` | HTTP timeout in seconds |
| `--verbose` | off | Log request URL, method, params to stderr |

---

## For AI agents

### Auth

Agents in CI and non-interactive environments prefer env vars — no TTY required:

```bash
# Credentials (token obtained and cached automatically on first call)
export SWEB_LOGIN=account@example.com
export SWEB_PASSWORD=YOUR_ACCOUNT_PASSWORD

# OR supply a pre-obtained bearer token (skips credential exchange)
export SWEB_TOKEN=YOUR_BEARER_TOKEN
```

Alternatively, if a human has already run `sweb auth login` on the machine, agents can
rely on the pre-cached token and persisted login — no env vars required. Use
`sweb auth status` to verify the cached state before assuming credentials are available.

### Discovery-first workflow

Before calling `sweb call` with an unfamiliar section or method, use the offline
discovery commands to find the correct names — no credentials or network needed:

```bash
# 1. List all known sections
sweb sections

# 2. List methods in a section
sweb methods domains/dns

# 3. Inspect a specific method (params, types, example)
sweb describe domains/dns info
```

Note that section paths use `/` as the separator: `domains/dns`, not `domains_dns`.

### Parse JSON output

Default output is always valid JSON on success — no extra flags needed.

```python
import subprocess, json

result = subprocess.run(
    ["sweb", "domains", "list"],
    capture_output=True,
    text=True,
)
if result.returncode != 0:
    error = json.loads(result.stderr)["error"]
    raise RuntimeError(error)
domains = json.loads(result.stdout)
```

```bash
# Shell with jq
sweb domains list | jq '.[].domain'
sweb domains info example.com | jq '.status'
sweb call pay index | jq '.balance'
sweb dns list example.com | jq '.[] | select(.type == "A")'
```

### Typed section commands in agent/CI mode

Read-only methods (those whose first camelCase token is `get`, `index`, `is`, `list`,
`download`, etc.) run immediately with no confirmation:

```bash
sweb pay getBalance
sweb db databaseGetList
sweb mail getDomainsList
sweb ssl index
```

Destructive methods (any token matching `create`, `add`, `edit`, `remove`, `delete`,
`set`, `buy`, `rename`, etc.) require `--yes`. Use `--dry-run` first to see the exact
JSON-RPC payload without making a network call:

```bash
# Preview
sweb mail createMbox --domain example.com --mbox info --password secret --dry-run

# Apply
sweb mail createMbox --domain example.com --mbox info --password secret --yes
```

The `--param key=value` flag (repeatable, JSON-decoded) and `--params-json '{...}'`
are available on every method as escape hatches for parameters not covered by
generated flags.

### DNS writes in agent/CI mode

All `set-*` DNS commands require `--yes` when running non-interactively. Use `--dry-run`
first to inspect the payload:

```bash
# Inspect the payload without making a network call
sweb dns set-txt example.com --value "v=spf1 ~all" --dry-run

# Apply when confirmed
sweb dns set-txt example.com --value "v=spf1 ~all" --yes
```

### Error handling

| `returncode` | Meaning | Parse from |
|------|---------|------------|
| 0 | Success | `stdout` — valid JSON |
| 1 | API error | `stderr` — `{"error": "..."}` |
| 2 | Auth error | `stderr` |
| 3 | Usage/config error | `stderr` |

Do not pass `--table` from agent code — it produces human-formatted text, not JSON.

### Token caching behavior

On first authenticated call the token is written to `~/.config/sweb-cli/token.json` (0600).
Subsequent calls reuse it. On `AuthError` the client auto-refreshes once and retries —
transparent to callers. The account credential is never written to the token cache.

### Quick reference

```bash
# Discovery (offline, no creds)
sweb sections
sweb methods domains/dns
sweb describe domains/dns info

# Domains
sweb domains list
sweb domains info example.com
sweb domains move example.com

# DNS (read)
sweb dns list example.com
sweb dns export example.com

# DNS (write — always use --dry-run first in agents)
sweb dns set-txt example.com --value "..." --dry-run
sweb dns set-txt example.com --value "..." --yes
sweb dns set-mx example.com --priority 10 --value mail.example.com --yes
sweb dns set-main example.com --type A --value 1.2.3.4 --yes

# Typed section commands (read-only — run immediately)
sweb pay getBalance
sweb db databaseGetList
sweb mail getDomainsList
sweb ssl index

# Typed section commands (destructive — --yes required, --dry-run available)
sweb mail createMbox --domain example.com --mbox info --password secret --dry-run
sweb mail createMbox --domain example.com --mbox info --password secret --yes
sweb vps rename --param id=12345 --param name=new-name --yes

# Generic passthrough
sweb call pay index
sweb call <section> <method>
sweb call <section> <method> --param key=value --param other=true
sweb call <section> <method> --params-json '{"key":"value"}'
sweb call domains/dns info --param domain=example.com
sweb call new/section newMethod --no-validate

# Debug: logs to stderr, stdout stays clean JSON
sweb --verbose domains list
```

---

## Known API sections

The bundled catalog covers 28 sections. Use `sweb sections` for the authoritative list.
Representative sections:

| Section | Example methods | Notes |
|---------|----------------|-------|
| `domains` | `index`, `move` | Domain list, transfer |
| `domains/dns` | `info`, `getFile`, `editMx`, `editTxt`, `editNS`, `editSrv`, `editMain` | DNS management; use `sweb dns *` subcommands |
| `pay` | `index` | Balance and payment history |
| `vh/hosting` | `index` | Shared hosting |
| `vh/mail` | `index` | Mail accounts |
| `vh/ssl` | `index` | SSL certificates |
| `vh/backup` | `index` | Backups |
| `vh/cron` | `index` | Cron tasks |
| `vh/disk-usage` | `index` | Disk usage stats |
| `vps` | `index` | VPS instances |

Run `sweb sections` to see all 28 sections with method counts.

---

## Catalog refresh

The bundled `sweb_cli/catalog.json` is generated by `scripts/scrape_catalog.py` from
page dumps of apidoc.sweb.ru (a JS SPA that requires a browser to render). To refresh:

1. **Capture** each section page via cmux browser (see docstring in `scrape_catalog.py`
   for the exact `cmux browser` commands).
2. **Parse** the dumps:
   ```bash
   python scripts/scrape_catalog.py \
     --raw-dir tests/fixtures/catalog_raw \
     --out sweb_cli/catalog.json
   ```
