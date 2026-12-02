#!/usr/bin/env python3
"""Probe Supabase tables with the public anon key.

This script is deliberately read-only and prints no row data. It answers one
question: can an anonymous caller see rows in a table that should be protected?

Usage:
    export SUPABASE_URL="https://<project>.supabase.co"
    export SUPABASE_ANON_KEY="<anon-key>"
    python scripts/security/verify_supabase_anon_access.py

Exit codes:
    0 = every probed table denied anon or returned zero rows
    1 = at least one unexpected table returned rows
    2 = missing configuration / invalid anon key

Never use the service_role key here. The script refuses a JWT whose payload
contains "service_role".
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

import httpx

DEFAULT_TABLES = [
    "velo_learning_events",
    "canonical_learning_events",
    "canonical_model_scorecards",
    "velo_job_runs",
    "velo_mission_control",
    "velo_report_artifacts",
    "market_manipulation_shadow",
    "new_build_horse_passports",
    "race_truth_audits",
    "rp_ingestion_runs",
    "runtime_overrides",
    "velo_council_runs",
    "velo_doctrine_registry",
    "velo_model_comparison_ledger",
    "racing_horses",
    "racing_jockeys",
    "racing_trainers",
    "racing_owners",
    "racing_courses",
    "racing_horse_runs",
    "racing_today_cards",
    "racing_today_runners",
    "races",
    "runners",
]

# These two have explicit anon SELECT policies in the migration tree. They are
# reported separately so a reviewer can confirm the public-by-design decision.
DEFAULT_PUBLIC = {"races", "runners"}


@dataclass
class Probe:
    table: str
    status: int | None
    rows: int | None
    verdict: str
    detail: str


def _jwt_has_service_role(token: str) -> bool:
    parts = token.split(".")
    if len(parts) != 3:
        return False
    try:
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        decoded = base64.urlsafe_b64decode(payload.encode("ascii"))
        data = json.loads(decoded.decode("utf-8"))
    except Exception:
        return False
    return data.get("role") == "service_role"


def _probe_one(
    client: httpx.Client,
    base_url: str,
    anon_key: str,
    table: str,
    public_tables: set[str],
) -> Probe:
    url = f"{base_url.rstrip('/')}/rest/v1/{table}"
    headers = {
        "apikey": anon_key,
        "Authorization": f"Bearer {anon_key}",
        "Prefer": "count=exact",
    }
    try:
        response = client.get(
            url,
            params={"select": "*", "limit": "1"},
            headers=headers,
            timeout=15.0,
        )
    except Exception as exc:  # network error, DNS, TLS
        return Probe(table, None, None, "ERROR", type(exc).__name__)

    if response.status_code in (401, 403, 404):
        return Probe(table, response.status_code, None, "DENIED", "anon cannot read")

    if response.status_code >= 500:
        return Probe(table, response.status_code, None, "ERROR", "server error")

    if response.status_code != 200:
        return Probe(table, response.status_code, None, "ERROR", "unexpected status")

    try:
        payload = response.json()
    except Exception:
        return Probe(table, 200, None, "ERROR", "non-JSON response")

    rows = len(payload) if isinstance(payload, list) else 0
    if rows == 0:
        return Probe(table, 200, 0, "EMPTY", "no rows visible")

    if table in public_tables:
        return Probe(table, 200, rows, "PUBLIC", "rows visible; documented public table")

    return Probe(table, 200, rows, "LEAK", "rows visible to anon")


def run(
    base_url: str,
    anon_key: str,
    tables: Iterable[str],
    public_tables: set[str],
) -> list[Probe]:
    results: list[Probe] = []
    with httpx.Client() as client:
        for table in tables:
            results.append(_probe_one(client, base_url, anon_key, table, public_tables))
    return results


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--table",
        action="append",
        dest="tables",
        help="probe only this table (repeatable; default: built-in sensitive list)",
    )
    parser.add_argument(
        "--allow-public",
        default=",".join(sorted(DEFAULT_PUBLIC)),
        help="comma-separated tables where rows are expected to be public",
    )
    parser.add_argument("--output", type=Path, help="write a sanitized JSON report")
    args = parser.parse_args(argv[1:])

    base_url = os.environ.get("SUPABASE_URL", "").strip()
    anon_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    if not base_url or not anon_key:
        print("error: SUPABASE_URL and SUPABASE_ANON_KEY are required", file=sys.stderr)
        return 2
    if _jwt_has_service_role(anon_key):
        print("error: refusing to run with a service_role JWT", file=sys.stderr)
        return 2

    public_tables = {
        value.strip() for value in args.allow_public.split(",") if value.strip()
    }
    tables = args.tables or DEFAULT_TABLES
    results = run(base_url, anon_key, tables, public_tables)

    for probe in results:
        status = "-" if probe.status is None else str(probe.status)
        rows = "-" if probe.rows is None else str(probe.rows)
        print(f"{probe.table}: {probe.verdict} status={status} rows={rows} ({probe.detail})")

    leaks = [probe for probe in results if probe.verdict == "LEAK"]
    errors = [probe for probe in results if probe.verdict == "ERROR"]
    print(
        f"summary: {len(results)} tables, {len(leaks)} unexpected readable, "
        f"{len(errors)} errors"
    )

    if args.output:
        sanitized = [asdict(probe) for probe in results]
        args.output.write_text(json.dumps(sanitized, indent=2) + "\n", encoding="utf-8")
        print(f"sanitized report: {args.output}")

    return 1 if leaks or errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
