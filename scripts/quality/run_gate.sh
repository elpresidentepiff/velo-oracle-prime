#!/usr/bin/env bash
# Run the VÉLØ trust gate: the deterministic subset of tests that must be green
# before a release or a merge to main.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-python3}"
MANIFEST="tests/gate/GATE_TESTS.txt"

if [ ! -f "$MANIFEST" ]; then
  echo "Gate manifest not found: $MANIFEST" >&2
  exit 2
fi

mapfile -t FILES < <(grep -vE '^\s*(#|$)' "$MANIFEST")
if [ "${#FILES[@]}" -eq 0 ]; then
  echo "Gate manifest is empty" >&2
  exit 2
fi

exec "$PYTHON" -m pytest "${FILES[@]}" tests/gate/test_gate_manifest.py \
  --tb=short -p no:warnings "$@"
