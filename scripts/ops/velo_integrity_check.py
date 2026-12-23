#!/usr/bin/env python3
"""
VELO Pipeline Integrity Check
==============================
Runs after pipeline completion. Verifies critical artefacts exist for today.
Sends Telegram alert for any missing artefact — no silent failures.

Usage:
    python scripts/ops/velo_integrity_check.py [--date YYYY-MM-DD] [--mode morning|eod|both]

Called automatically at the end of run_full_raceday.py and run_full_raceday_eod.py.
"""

import argparse
import json
import os
import sys
import urllib.request
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def _telegram(text: str) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print(f"[INTEGRITY NO-TG]: {text[:120]}")
        return False
    try:
        body = json.dumps({"chat_id": chat_id, "text": text[:4096]}).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as e:
        print(f"[INTEGRITY TG FAIL]: {e}")
        return False


MORNING_ARTEFACTS = [
    ("velo_prime_verdicts_{date}.json",               "data",         "Morning scoring verdicts"),
    ("racecards_{date}_standard.json",                "data",         "Racecard data"),
    ("sidecar_stack_operator_card_{date}.json",       "data",         "Sidecar operator card"),
    ("dashboard_daily_predictions_{date}.json",       "data",         "Dashboard predictions"),
]

EOD_ARTEFACTS = [
    ("canonical_model_scorecard_{date}.csv",          "data/reports", "Canonical model scorecard"),
    ("canonical_learning_events_{date}.csv",          "data/reports", "Learning events"),
    ("run_full_raceday_eod_{date}.json",              "data/reports", "EOD run report"),
]


def check(date_str: str, mode: str) -> dict:
    # date_str = YYYY-MM-DD → underscore form = YYYY_MM_DD (used in all VELO filenames)
    datenodash = date_str.replace("-", "_")

    checks = []
    if mode in ("morning", "both"):
        for pattern, folder, label in MORNING_ARTEFACTS:
            fname = pattern.format(date=datenodash)
            path = ROOT / folder / fname
            exists = path.exists() and path.stat().st_size > 100
            checks.append({"label": label, "file": fname, "ok": exists})

    if mode in ("eod", "both"):
        for pattern, folder, label in EOD_ARTEFACTS:
            fname = pattern.format(date=datenodash)
            path = ROOT / folder / fname
            exists = path.exists() and path.stat().st_size > 100
            checks.append({"label": label, "file": fname, "ok": exists})

    failures = [c for c in checks if not c["ok"]]
    return {"date": date_str, "mode": mode, "checks": checks, "failures": failures}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--mode", default="both", choices=["morning", "eod", "both"])
    args = parser.parse_args()

    result = check(args.date, args.mode)
    failures = result["failures"]

    print(f"\n=== VELO Integrity Check {args.date} ({args.mode}) ===")
    for c in result["checks"]:
        status = "PASS" if c["ok"] else "FAIL"
        print(f"  {status:4}  {c['label']}")

    if failures:
        lines = [f"[VELO INTEGRITY FAIL] {args.date} {args.mode.upper()}"]
        for f in failures:
            lines.append(f"  MISSING: {f['label']} ({f['file']})")
        lines.append("Run the pipeline step manually to repair.")
        alert = "\n".join(lines)
        print(f"\n{alert}\n")
        _telegram(alert)
        sys.exit(1)
    else:
        print(f"\n  ALL PASS — {len(result['checks'])} artefacts verified.\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
