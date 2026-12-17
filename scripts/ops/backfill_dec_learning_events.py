#!/usr/bin/env python3
"""
backfill_dec_learning_events.py

Phase 4 backfill: re-build scorecards and learning events for Dec 1-16
after the Phase 2 international-race exclusion fix (commit 6a3812c1).

For each date with a local scorecard source:
  1. Re-run build_canonical_model_scorecard.py → regenerates CSV with
     correct result_source_complete (intl races excluded from universe)
  2. Re-run persist_canonical_model_scorecard.py --execute → upserts
     corrected scorecard to Supabase (idempotent, stable conflict key)
  3. Re-run build_canonical_learning_events.py --execute --delete-and-rebuild
     → deletes stale learning events, inserts corrected ones

Usage:
  PYTHONPATH=. python scripts/ops/backfill_dec_learning_events.py --dry-run
  PYTHONPATH=. python scripts/ops/backfill_dec_learning_events.py --execute
  PYTHONPATH=. python scripts/ops/backfill_dec_learning_events.py --execute --date 2026-12-16
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

BACKFILL_DATES = [
    "2026-12-01",
    "2026-12-03",
    "2026-12-04",
    "2026-12-05",
    "2026-12-09",
    "2026-12-10",
    "2026-12-11",
    "2026-12-12",
    "2026-12-13",
    "2026-12-14",
    "2026-12-15",
    "2026-12-16",
]


def _run(cmd: list[str], dry_run: bool) -> bool:
    print(f"  {'[DRY-RUN] ' if dry_run else ''}$ {' '.join(cmd)}")
    if dry_run:
        return True
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print(f"  FAILED (exit {result.returncode})")
        return False
    return True


def _date_tag(date: str) -> str:
    return date.replace("-", "_")


def run_date(date: str, dry_run: bool) -> bool:
    tag = _date_tag(date)
    csv_path = ROOT / "data" / "reports" / f"canonical_model_scorecard_{tag}.csv"
    python = str(ROOT / "venv" / "bin" / "python")

    print(f"\n{'='*60}")
    print(f"DATE: {date}")
    print(f"{'='*60}")

    # Step 1: rebuild scorecard CSV
    print("\nStep 1: rebuild scorecard CSV")
    ok = _run([python, "scripts/ops/build_canonical_model_scorecard.py", "--date", date], dry_run)
    if not ok:
        return False

    # Step 2: persist scorecard to Supabase
    print("\nStep 2: persist scorecard to Supabase")
    ok = _run([
        python, "scripts/ops/persist_canonical_model_scorecard.py",
        "--date", date,
        "--csv", str(csv_path),
        "--execute",
    ], dry_run)
    if not ok:
        return False

    # Step 3: rebuild learning events (delete-and-rebuild)
    print("\nStep 3: rebuild learning events (delete-and-rebuild)")
    ok = _run([
        python, "scripts/ops/build_canonical_learning_events.py",
        "--date", date,
        "--execute",
        "--delete-and-rebuild",
    ], dry_run)
    if not ok:
        return False

    print(f"\n  OK: {date}")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Dec 1-16 scorecards and learning events.")
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--date", help="Run only this date (YYYY-MM-DD) instead of all backfill dates")
    args = parser.parse_args()
    execute = args.execute

    if args.date:
        if args.date not in BACKFILL_DATES:
            print(f"WARNING: {args.date} not in canonical backfill list; running anyway")
        dates = [args.date]
    else:
        dates = BACKFILL_DATES

    dry_run = not execute
    mode = "EXECUTE" if execute else "DRY_RUN"
    print(f"Mode: {mode}")
    print(f"Dates to process ({len(dates)}): {', '.join(dates)}")

    failures = []
    for date in dates:
        ok = run_date(date, dry_run=dry_run)
        if not ok:
            failures.append(date)
            print(f"  STOPPING on first failure — fix {date} then re-run with --date {date}")
            break

    print(f"\n{'='*60}")
    if failures:
        print(f"BACKFILL FAILED on: {', '.join(failures)}")
        sys.exit(1)
    else:
        processed = len(dates) - len(failures)
        status = "DRY RUN complete" if dry_run else f"BACKFILL complete"
        print(f"{status}: {processed}/{len(dates)} dates processed")
        if dry_run:
            print("Re-run with --execute to apply changes.")


if __name__ == "__main__":
    main()
