"""Read-only pipeline status: one JSON object for scoring and Sigma EOD truth.

This is deliberately not a new pipeline. It reads the latest ``pipeline_runs``
row for the scoring service and the results-reconciliation service, then reports
what actually happened: terminal status, run state, commit SHA, races and
results processed, and explicit flags for the failure modes that used to look
green (a PASS with zero runners/results, a stalled run, mismatched commits).

Usage:
    python scripts/ops/pipeline_status.py --date 2026-12-01
    python scripts/ops/pipeline_status.py --date 2026-12-01 --json-out /tmp/status.json

Requires SUPABASE_URL and SUPABASE_SERVICE_KEY (or SUPABASE_SERVICE_ROLE_KEY).
No row data is modified. Exit code is 0 for PASS, 2 for DEGRADED/FAIL, 3 for
UNKNOWN/RUNNING so a caller can gate on it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
SCORING_SERVICE = "velo-prime-scoring"
SIGMA_SERVICE = "velo-results-sigma"
STALE_AFTER_HOURS = 2.0

RUN_FIELDS = (
    "id,service_name,run_type,source_date,status,run_state,started_at,finished_at,"
    "races_processed,runners_processed,results_processed,error_message,trigger_source,"
    "commit_sha,environment"
)


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _age_hours(started_at: Any, now: datetime) -> float | None:
    started = _parse_dt(started_at)
    if started is None:
        return None
    return round((now - started).total_seconds() / 3600.0, 2)


def _latest(rows: list[dict] | None) -> dict:
    return (rows or [{}])[0]


def build_status(
    *,
    date: str,
    scoring_rows: list[dict] | None,
    sigma_rows: list[dict] | None,
    code_commit: str | None = None,
    now: datetime | None = None,
) -> dict:
    """Pure status object; no network, no writes, deterministic with ``now``."""
    now = now or datetime.now(UTC)
    scoring = _latest(scoring_rows)
    sigma = _latest(sigma_rows)
    flags: list[str] = []

    scoring_status = str(scoring.get("status") or "").upper()
    sigma_status = str(sigma.get("status") or "").upper()
    scoring_state = str(scoring.get("run_state") or "").lower()
    sigma_state = str(sigma.get("run_state") or "").lower()
    scoring_runners = _int(scoring.get("runners_processed"))
    sigma_races = _int(sigma.get("races_processed"))
    sigma_results = _int(sigma.get("results_processed"))

    if sigma_status == "PASS" and (sigma_races <= 0 or sigma_results <= 0):
        flags.append("SIGMA_FALSE_PASS_EMPTY_RUN")
    if scoring_status == "PASS" and "runners_processed" in scoring and scoring_runners <= 0:
        flags.append("SCORING_FALSE_PASS_ZERO_RUNNERS")

    commits = {
        str(row.get("commit_sha")).strip()
        for row in (scoring, sigma)
        if str(row.get("commit_sha") or "").strip()
    }
    if len(commits) > 1:
        flags.append("COMMIT_SHA_MISMATCH")
    if code_commit and commits and code_commit not in commits:
        flags.append("STATUS_CODE_COMMIT_NOT_DEPLOYED")

    for name, row, state in (("SCORING", scoring, scoring_state), ("SIGMA", sigma, sigma_state)):
        age = _age_hours(row.get("started_at"), now)
        if state == "running" and age is not None and age > STALE_AFTER_HOURS:
            flags.append(f"{name}_RUN_STALLED")

    statuses = {scoring_status, sigma_status}
    states = {scoring_state, sigma_state}
    if not scoring and not sigma:
        overall = "UNKNOWN"
    elif "FAIL" in statuses:
        overall = "FAIL"
    elif "running" in states and not any(flag.endswith("_RUN_STALLED") for flag in flags):
        overall = "RUNNING"
    elif flags:
        overall = "DEGRADED"
    elif scoring_status == "PASS" and sigma_status == "PASS":
        overall = "PASS"
    else:
        overall = "UNKNOWN"

    def summary(row: dict, state: str) -> dict:
        return {
            "run_id": row.get("id"),
            "service_name": row.get("service_name"),
            "run_type": row.get("run_type"),
            "status": row.get("status"),
            "run_state": row.get("run_state"),
            "started_at": row.get("started_at"),
            "finished_at": row.get("finished_at"),
            "age_hours": _age_hours(row.get("started_at"), now),
            "races_processed": row.get("races_processed"),
            "runners_processed": row.get("runners_processed"),
            "results_processed": row.get("results_processed"),
            "trigger_source": row.get("trigger_source"),
            "commit_sha": row.get("commit_sha"),
            "environment": row.get("environment"),
            "error_message": row.get("error_message"),
            "terminal": state == "completed",
        }

    return {
        "date": date,
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "code_commit": code_commit or None,
        "overall_status": overall,
        "alert_required": overall not in ("PASS", "RUNNING"),
        "flags": sorted(set(flags)),
        "scoring": summary(scoring, scoring_state),
        "sigma": summary(sigma, sigma_state),
    }


def _headers() -> dict[str, str]:
    key = os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
    }


def _get(service_name: str, date: str) -> list[dict]:
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    if not url or not (_headers()["apikey"]):
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY/SUPABASE_SERVICE_ROLE_KEY are required")
    params = urllib.parse.urlencode(
        {
            "select": RUN_FIELDS,
            "service_name": f"eq.{service_name}",
            "source_date": f"eq.{date}",
            "order": "started_at.desc",
            "limit": "1",
        }
    )
    request = urllib.request.Request(f"{url}/rest/v1/pipeline_runs?{params}", headers=_headers())
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())


def fetch_status(date: str, *, code_commit: str | None = None) -> dict:
    return build_status(
        date=date,
        scoring_rows=_get(SCORING_SERVICE, date),
        sigma_rows=_get(SIGMA_SERVICE, date),
        code_commit=code_commit,
    )


def exit_code_for(status: dict) -> int:
    overall = status.get("overall_status")
    if overall == "PASS":
        return 0
    if overall in ("DEGRADED", "FAIL"):
        return 2
    return 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=datetime.now(ZoneInfo("Europe/London")).date().isoformat())
    parser.add_argument("--json-out", default=None, help="Also write the status object here")
    parser.add_argument("--code-commit", default=os.getenv("VELO_CODE_COMMIT") or os.getenv("RAILWAY_GIT_COMMIT_SHA"))
    args = parser.parse_args(argv)

    status = fetch_status(args.date, code_commit=args.code_commit)
    text = json.dumps(status, indent=2)
    print(text)
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(text + "\n", encoding="utf-8")
    return exit_code_for(status)


if __name__ == "__main__":
    sys.exit(main())
