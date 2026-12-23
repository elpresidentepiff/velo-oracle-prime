#!/usr/bin/env python3
"""Read-only preflight: is each UK/IRE racing day enriched BEFORE its morning run?

For every date it asks two questions and compares the answers:
  1. Does FormFav's provider list UK/IRE meetings for that date? (provider API, read-only)
  2. Does the stored enrichment meet the SAME bar the 07:00 gate enforces?
     (formfav_readiness.evaluate over formfav_races/runner_form: Supabase REST, read-only)

Nothing is written, no Telegram is sent, no gate is relaxed. A date is only reported READY when
formfav_readiness.evaluate returns no failures; that is the gate itself, not a lookalike.

    PYTHONPATH=. venv/bin/python scripts/ops/racing_day_preflight.py --dates 2026-12-24 2026-12-25 2026-12-26

Exit 2 when any date the provider lists UK/IRE meetings for is not enriched, else 0.
"""
from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

UK_IRE = ("gb", "ie")

PROVIDER_LISTS_NO_UK_IRE = "PROVIDER_LISTS_NO_UK_IRE"  # no card yet, or no racing: check a calendar
NOT_ENRICHED = "NOT_ENRICHED"  # provider lists UK/IRE meetings; stored data fails the gate bar
READY = "READY"  # provider lists UK/IRE meetings; stored data passes the gate bar
PROVIDER_ERROR = "PROVIDER_ERROR"


def provider_uk_ire(client: Any, date: str) -> dict[str, int]:
    """UK/IRE meetings FormFav lists for ``date`` (abandoned ones counted separately)."""
    payload = client.meetings(date, timezone="UTC")
    meetings = [m for m in (payload.get("meetings") or []) if isinstance(m, dict)]
    ukie = [m for m in meetings if str(m.get("country") or "").lower() in UK_IRE]
    return {
        "provider_total": len(meetings),
        "uk_ire_meetings": sum(1 for m in ukie if not m.get("abandoned")),
        "uk_ire_abandoned": sum(1 for m in ukie if m.get("abandoned")),
    }


def date_status(
    date: str,
    *,
    provider: Callable[[str], dict[str, int]],
    stored: Callable[[str], dict[str, Any]],
    evaluate: Callable[..., list[str]],
    now: datetime,
) -> dict[str, Any]:
    try:
        listed = provider(date)
    except Exception as exc:  # a provider outage must be visible, never read as "no racing"
        return {"date": date, "status": PROVIDER_ERROR, "detail": f"{type(exc).__name__}: {str(exc)[:120]}"}
    stats = stored(date)
    out: dict[str, Any] = {"date": date, **listed, "stored_races": stats.get("races", 0)}
    if listed["uk_ire_meetings"] == 0:
        out["status"] = PROVIDER_LISTS_NO_UK_IRE
        return out
    failures = evaluate(stats, now=now, require_predictions=False)
    out["failures"] = failures
    out["status"] = NOT_ENRICHED if failures else READY
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dates", nargs="+", help="YYYY-MM-DD dates (default: today and the next 3 days, UTC)")
    args = ap.parse_args()
    now = datetime.now(UTC)
    dates = args.dates or [(now.date() + timedelta(days=d)).isoformat() for d in range(4)]

    from app.core.runtime_env import load_optional_env_file

    load_optional_env_file(ROOT / ".env")
    from scripts.ops import formfav_readiness as ready
    from src.velo.formfav_client import FormFavClient

    client = FormFavClient()
    rows = [
        date_status(
            d,
            provider=lambda x: provider_uk_ire(client, x),
            stored=lambda x: ready.collect(x, set(UK_IRE)),
            evaluate=ready.evaluate,
            now=now,
        )
        for d in dates
    ]
    for r in rows:
        line = f"{r['date']}  {r['status']:<25}"
        if r["status"] != PROVIDER_ERROR:
            line += f" provider UK/IRE meetings={r['uk_ire_meetings']} (abandoned {r['uk_ire_abandoned']}) of {r['provider_total']}; stored races={r['stored_races']}"
        else:
            line += f" {r['detail']}"
        print(line)
        for failure in r.get("failures", []):
            print(f"             - {failure}")
    blocked = [r for r in rows if r["status"] in (NOT_ENRICHED, PROVIDER_ERROR)]
    return 2 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
