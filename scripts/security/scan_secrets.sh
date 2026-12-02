#!/usr/bin/env bash
# Scan the working tree (default) or the staged index (--staged) for secrets.
#
# gitleaks 8.30.1's `git --staged` mode reports "0 commits scanned" on this
# build, so staged mode exports the index to a temporary tree and runs the
# working `dir` scanner over it. File paths in the report stay relative to the
# repository root.
#
# Output is deliberately sanitized: rule id, file and line only. gitleaks
# --redact redacts the Secret field but not always the Match field for
# composite rules, so raw JSON reports are treated as secret material and are
# deleted on exit. Never add -v here.
#
# Usage:
#   scripts/security/scan_secrets.sh
#   scripts/security/scan_secrets.sh --staged
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="${GITLEAKS_VERSION:-8.30.1}"
BIN_DIR="${GITLEAKS_BIN_DIR:-$ROOT/.cache/security}"
BIN="$BIN_DIR/gitleaks"

MODE="dir"
if [ "${1:-}" = "--staged" ]; then
  MODE="staged"
  shift
fi

if [ ! -x "$BIN" ]; then
  mkdir -p "$BIN_DIR"
  case "$(uname -m)" in
    aarch64|arm64) ARCH="arm64" ;;
    x86_64|amd64)  ARCH="x64" ;;
    *) echo "Unsupported architecture: $(uname -m)" >&2; exit 2 ;;
  esac
  URL="https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/gitleaks_${VERSION}_linux_${ARCH}.tar.gz"
  echo "Downloading gitleaks ${VERSION} (${ARCH})..." >&2
  curl -sSL "$URL" | tar -xz -C "$BIN_DIR" gitleaks
fi

cd "$ROOT"

REPORT="$(mktemp "${TMPDIR:-/tmp}/velo-gitleaks.XXXXXX.json")"
SCAN_TREE=""
cleanup() {
  rm -f "$REPORT"
  if [ -n "$SCAN_TREE" ]; then
    rm -rf "$SCAN_TREE"
  fi
}
trap cleanup EXIT

SCAN_TARGET="."
CONFIG=".gitleaks.toml"
if [ "$MODE" = "staged" ]; then
  SCAN_TREE="$(mktemp -d "${TMPDIR:-/tmp}/velo-staged.XXXXXX")"

  # Export every added/copied/modified staged file at its repository-relative
  # path. Deleted files are not scanned. Files over 10 MB are skipped, matching
  # the working-tree scanner's max-target-megabytes setting.
  while IFS= read -r -d '' file; do
    case "$file" in
      /*|../*|*/../*) continue ;;
    esac
    size="$(git cat-file -s ":$file" 2>/dev/null || echo 0)"
    if [ "$size" -gt 10485760 ]; then
      continue
    fi
    mkdir -p "$SCAN_TREE/$(dirname "$file")"
    git show ":$file" > "$SCAN_TREE/$file"
  done < <(git diff --cached --name-only -z --diff-filter=ACM)

  # Scan from inside the temp tree so report paths are repository-relative.
  cd "$SCAN_TREE"
  CONFIG="$ROOT/.gitleaks.toml"
fi

set +e
"$BIN" dir "$SCAN_TARGET" \
  --config "$CONFIG" \
  --redact \
  --max-target-megabytes 10 \
  --report-format json \
  --report-path "$REPORT" \
  --exit-code 0 \
  --no-banner
SCAN_STATUS=$?
set -e

if [ "$SCAN_STATUS" -ne 0 ]; then
  echo "secret scan: gitleaks failed with exit code $SCAN_STATUS" >&2
  exit "$SCAN_STATUS"
fi

python3 "$ROOT/scripts/security/summarize_gitleaks.py" "$REPORT"
