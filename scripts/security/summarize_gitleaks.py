#!/usr/bin/env python3
"""Print a value-free summary of a gitleaks JSON report.

gitleaks --redact redacts the Secret field but does not reliably redact the
Match field for composite rules. This module never reads or prints Match or
Secret. It is the only approved way to surface a gitleaks report in CI logs.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def summarize(path: Path) -> int:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # fail closed
        print(f"secret scan: could not parse report: {exc}", file=sys.stderr)
        return 2

    if not isinstance(data, list):
        print("secret scan: report is not a JSON array", file=sys.stderr)
        return 2

    for finding in data:
        if not isinstance(finding, dict):
            continue
        rule = finding.get("RuleID", "unknown-rule")
        file_name = finding.get("File", "?")
        line = finding.get("StartLine", "?")
        print(f"secret scan: {rule} at {file_name}:{line}")

    print(f"secret scan: {len(data)} finding(s)")
    return 1 if data else 0


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: summarize_gitleaks.py <report.json>", file=sys.stderr)
        return 2
    return summarize(Path(argv[1]))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
