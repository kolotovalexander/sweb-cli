#!/usr/bin/env bash
# Install `sweb` globally (on PATH, no venv activation needed).
# Prefers pipx (isolated, recommended); falls back to `pip install --user`.
# Idempotent: re-running upgrades the existing install.
#
# Usage:  bash scripts/install-global.sh
set -euo pipefail

PKG_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if command -v pipx >/dev/null 2>&1; then
  echo "installing via pipx (isolated) from $PKG_DIR ..." >&2
  pipx install --force "$PKG_DIR"
  hash -r 2>/dev/null || true
  echo "installed. 'sweb' is on PATH via pipx." >&2
  command -v sweb || echo "(restart your shell if 'sweb' is not found yet)" >&2
  exit 0
fi

echo "pipx not found; falling back to 'pip install --user'." >&2
PY="${PYTHON:-python3}"
"$PY" -m pip install --user --upgrade "$PKG_DIR"

USER_BIN="$("$PY" -c 'import site,sys,os; print(os.path.join(site.getuserbase(),"bin"))')"
echo "installed to $USER_BIN. Ensure it is on PATH:" >&2
echo "  export PATH=\"$USER_BIN:\$PATH\"" >&2
command -v sweb || echo "(add the line above to your shell profile, then restart the shell)" >&2
