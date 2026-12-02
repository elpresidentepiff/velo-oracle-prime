#!/usr/bin/env bash
# Block production imports of the permanently decommissioned Racing API.
#
# The guard modules in src/integrations/ are allowed: they exist only so
# legacy imports fail loudly instead of raising ModuleNotFoundError. No other
# production module may import racing_client or racing_api.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

SCAN_DIRS=(src app workers new_build_velo)
PATTERN='(from|import)[[:space:]]+.*(^|\.)(racing_client|racing_api)([[:space:]]|\.|$)'
CALL_PATTERN='\b(RacingClient|RacingAPIClient)[[:space:]]*\('
ALLOWED='^src/integrations/(__init__|racing_api|racing_client)\.py:'

matches="$(
  grep -rnE "$PATTERN|$CALL_PATTERN" \
    --include='*.py' \
    "${SCAN_DIRS[@]}" 2>/dev/null || true
)"

violations="$(printf '%s\n' "$matches" | grep -vE "$ALLOWED" | grep -v '^$' || true)"

if [ -n "$violations" ]; then
  echo "retired dependency gate: FAILED" >&2
  echo "The Racing API is decommissioned. Remove these production references:" >&2
  printf '%s\n' "$violations" >&2
  exit 1
fi

echo "retired dependency gate: OK (no production Racing API imports)"
