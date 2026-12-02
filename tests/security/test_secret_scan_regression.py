"""Regression tests for the VÉLØ secret-scan gate.

The tests use a synthetic Supabase-style token that is obviously fake. They
never print a gitleaks Match or Secret field; the sanitizer test deliberately
puts a marker value in Match and asserts it does not appear in the output.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / ".gitleaks.toml"
SUMMARIZER = REPO_ROOT / "scripts" / "security" / "summarize_gitleaks.py"
FAKE_TOKEN = "sbp_" + ("a" * 40)


def _gitleaks_binary() -> str:
    candidates = [
        os.environ.get("GITLEAKS_BIN"),
        str(REPO_ROOT / ".cache" / "security" / "gitleaks"),
        shutil.which("gitleaks"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    pytest.skip(
        "gitleaks is not installed; run scripts/security/scan_secrets.sh first "
        "or set GITLEAKS_BIN"
    )


def _scan(directory: Path, report: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            _gitleaks_binary(),
            "dir",
            str(directory),
            "--config",
            str(CONFIG),
            "--redact",
            "--report-format",
            "json",
            "--report-path",
            str(report),
            "--exit-code",
            "0",
            "--no-banner",
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _rule_ids(report: Path) -> list[str]:
    if not report.exists():
        return []
    data = json.loads(report.read_text(encoding="utf-8"))
    return [str(item.get("RuleID", "")) for item in data if isinstance(item, dict)]


def test_synthetic_supabase_pat_is_blocked(tmp_path: Path) -> None:
    source = tmp_path / "leak.py"
    source.write_text(f'TOKEN = "{FAKE_TOKEN}"\n', encoding="utf-8")
    report = tmp_path / "report.json"

    result = _scan(tmp_path, report)
    assert result.returncode == 0, result.stderr
    assert "supabase-personal-access-token" in _rule_ids(report)


def test_clean_file_is_not_blocked(tmp_path: Path) -> None:
    source = tmp_path / "clean.py"
    source.write_text('TOKEN = "not-a-secret"\n', encoding="utf-8")
    report = tmp_path / "report.json"

    result = _scan(tmp_path, report)
    assert result.returncode == 0, result.stderr
    assert _rule_ids(report) == []


def test_sanitizer_never_prints_match_value(tmp_path: Path) -> None:
    marker = "REAL_SECRET_VALUE_MUST_NOT_LEAK"
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            [
                {
                    "RuleID": "racing-api-basic-auth",
                    "File": "scripts/example.py",
                    "StartLine": 7,
                    "Secret": "REDACTED",
                    "Match": f'REDACTED = "{marker}"',
                }
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(SUMMARIZER), str(report)],
        capture_output=True,
        text=True,
        check=False,
    )

    combined = result.stdout + result.stderr
    assert result.returncode == 1
    assert "racing-api-basic-auth" in combined
    assert "scripts/example.py:7" in combined
    assert marker not in combined


def test_sanitizer_fails_closed_on_invalid_report(tmp_path: Path) -> None:
    report = tmp_path / "broken.json"
    report.write_text("{not-json", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(SUMMARIZER), str(report)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "could not parse report" in result.stderr


def test_sanitizer_accepts_empty_report(tmp_path: Path) -> None:
    report = tmp_path / "empty.json"
    report.write_text("[]", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(SUMMARIZER), str(report)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "0 finding(s)" in result.stdout
