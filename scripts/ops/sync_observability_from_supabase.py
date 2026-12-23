"""Read-only hydration of run-observability packets persisted by the Railway scorer.

Railway cron containers are ephemeral.  Since 2026-12-19 the daily scoring run
happens there (``pipeline_runs.trigger_source = railway_cron``), so the
``data/velo_run_observability_{date}_{run_id}.json`` packet is written on the
container's disk and then lost.  The packet *is* persisted durably to
``velo_report_artifacts`` (artifact_type ``velo_run_observability``), but nothing
brought it back to the laptop.  ``update_mission_control.py`` reads source truth
only from the local packet, so it reported ``UNKNOWN`` and the VELO Council
returned EVIDENCE_INCOMPLETE, which blocks the nightly learning handoff.

This script materialises those packets locally.  It never rescoring, never
writes to Supabase, and never overwrites a local packet whose content differs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "data"
ARTIFACT_TYPE = "velo_run_observability"

load_dotenv(ROOT / ".env")


def _base_url() -> str:
    value = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    if not value:
        raise RuntimeError("SUPABASE_URL not set")
    return value


def _headers() -> dict[str, str]:
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY")
    if not key:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_SERVICE_KEY) not set")
    return {"apikey": key, "Authorization": f"Bearer {key}"}


def _get(params: dict[str, str]) -> list[dict[str, Any]]:
    response = requests.get(
        f"{_base_url()}/rest/v1/velo_report_artifacts",
        headers=_headers(),
        params=params,
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise RuntimeError(f"unexpected velo_report_artifacts response: {type(payload).__name__}")
    return payload


def fetch_packets(date_str: str) -> list[dict[str, Any]]:
    return _get(
        {
            "select": "run_date,source_path,payload,persisted_at",
            "artifact_type": f"eq.{ARTIFACT_TYPE}",
            "run_date": f"eq.{date_str}",
            "order": "persisted_at.asc",
        }
    )


def hydrate_observability(date_str: str, output_dir: Path = DATA) -> dict[str, Any]:
    date_tag = date_str.replace("-", "_")
    name_re = re.compile(rf"^velo_run_observability_{date_tag}_[0-9a-fA-F]+\.json$")
    rows = fetch_packets(date_str)
    if not rows:
        return {"status": "NO_DURABLE_OBSERVABILITY_PACKET", "date": date_str, "written": [], "present": []}

    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    present: list[str] = []
    conflicts: list[str] = []
    skipped: list[str] = []
    for row in rows:
        # source_path comes from the database: take only the basename and insist
        # it matches the packet naming contract before touching the filesystem.
        name = Path(str(row.get("source_path") or "")).name
        payload = row.get("payload")
        if not name_re.match(name) or not isinstance(payload, dict):
            skipped.append(name or "<missing source_path>")
            continue
        target = output_dir / name
        if target.exists():
            try:
                same = json.loads(target.read_text(encoding="utf-8")) == payload
            except (OSError, ValueError):
                same = False
            (present if same else conflicts).append(name)
            continue
        target.write_text(json.dumps(payload, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
        written.append(name)

    usable = written + present
    if usable:
        status = "LOCAL_HYDRATED" if written else "ALREADY_LOCAL"
    else:
        status = "NO_USABLE_PACKET"
    return {
        "status": status,
        "date": date_str,
        "written": written,
        "present": present,
        "conflicts_left_untouched": conflicts,
        "skipped_invalid": skipped,
        "source": f"velo_report_artifacts/{ARTIFACT_TYPE}",
        "write_back": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True, help="Race date YYYY-MM-DD")
    parser.add_argument("--output-dir", type=Path, default=DATA)
    args = parser.parse_args()

    result = hydrate_observability(args.date, args.output_dir)
    print(json.dumps(result, indent=2, default=str))
    return 0 if result["status"] in {"LOCAL_HYDRATED", "ALREADY_LOCAL"} else 1


if __name__ == "__main__":
    sys.exit(main())
