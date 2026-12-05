#!/usr/bin/env python3
"""FormFav readiness gate: is the second source stored and fresh BEFORE RP lands?

Run this first (run_full_raceday.py Step 0). The RP capture is perishable and
local; FormFav is continuous and cloud-side. If FormFav's stored data for the
day is thin or stale, find out before spending the RP capture, not after.

Read-only (Supabase REST, same credentials as the worker). Exit 0 = ready,
2 = not ready, 0 with a SKIP message when Supabase credentials are absent
(this machine cannot check; Step 5.6 still enforces coverage after RP lands).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

IN_CHUNK = 40


def _parse(ts: Any) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/formfav_readiness.py')
        return None


def _service_key() -> str:
    return (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_KEY") or ""
    ).strip()


def _rest_get(path: str) -> list[dict[str, Any]]:
    url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    key = _service_key()
    req = urllib.request.Request(
        f"{url}/rest/v1/{path}",
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def collect(date: str, countries: set[str], fetch: Callable[[str], list[dict[str, Any]]] = _rest_get) -> dict[str, Any]:
    in_c = "in.(" + ",".join(sorted(countries)) + ")"
    races = fetch("formfav_races?" + urllib.parse.urlencode({
        "race_date": f"eq.{date}", "country": in_c, "select": "provider_race_key,updated_at", "limit": "5000"}))
    keys = [r["provider_race_key"] for r in races]
    # The live worker rewrites every in-window race row on each tick, so the newest of these is
    # its heartbeat: it says the worker is running, independently of how often form is re-read.
    heartbeats = [ts for ts in (_parse(r.get("updated_at")) for r in races) if ts]
    worker_heartbeat = max(heartbeats) if heartbeats else None
    with_form: set[str] = set()
    with_pred: set[str] = set()
    prediction_errors: list[str] = []
    runners = scratched = with_stats = with_speed = with_class = 0
    newest: datetime | None = None
    for i in range(0, len(keys), IN_CHUNK):
        chunk = keys[i:i + IN_CHUNK]
        in_k = "in.(" + ",".join(f'"{k}"' for k in chunk) + ")"
        for row in fetch("formfav_runner_form?" + urllib.parse.urlencode({
                "provider_race_key": in_k, "select": "provider_race_key,scratched,form_payload,updated_at"})):
            with_form.add(row["provider_race_key"])
            runners += 1
            scratched += 1 if row.get("scratched") else 0
            fp = row.get("form_payload") or {}
            with_stats += 1 if fp.get("stats") else 0
            with_speed += 1 if fp.get("speedMap") else 0
            with_class += 1 if fp.get("classProfile") else 0
            ts = _parse(row.get("updated_at"))
            if ts and (newest is None or ts > newest):
                newest = ts
        try:
            for row in fetch("formfav_predictions?" + urllib.parse.urlencode({
                    "provider_race_key": in_k, "select": "provider_race_key"})):
                with_pred.add(row["provider_race_key"])
        except Exception as exc:
            # Predictions are an independent benchmark. Their endpoint may be
            # unavailable without invalidating the factual form/context gate.
            prediction_errors.append(f"{type(exc).__name__}: {exc}")
    return {
        "date": date, "countries": sorted(countries), "races": len(keys),
        "races_with_form": len(with_form), "races_with_predictions": len(with_pred),
        "runners": runners, "scratched": scratched,
        "runners_with_stats": with_stats, "runners_with_speedmap": with_speed, "runners_with_class": with_class,
        "newest_form_update": newest.isoformat() if newest else None,
        "worker_heartbeat": worker_heartbeat.isoformat() if worker_heartbeat else None,
        "prediction_benchmark_errors": prediction_errors,
    }


# The worker re-reads a race's form every FORMFAV_FORM_REFRESH_SECONDS. In production that is six
# hours (formfav_factual_captures, 10-14 Nov 2026: 260 of the gaps between captures of a GB race
# are 6.0-6.1 h). The gate used to reject form older than three hours, so it passed only when the
# worker's six-hour cycle happened to land between 04:00 and 07:00 UTC. On 2026-11-15 a deploy at
# 01:00 moved the cycle to 01:05 / 07:09 and the 07:00 run was refused nine minutes before the
# refresh: no UK race was scored by the schedule that day.
#
# Two separate questions are now asked. Is the worker alive (its heartbeat is recent)? Is the
# stored form within one refresh cycle plus a margin?
DEFAULT_MAX_FORM_AGE = timedelta(hours=7)
DEFAULT_MAX_HEARTBEAT_AGE = timedelta(minutes=30)


def _hours_from_env(name: str, default: timedelta) -> timedelta:
    try:
        hours = float((os.getenv(name) or "").strip())
    except ValueError:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/formfav_readiness.py')
        return default
    return timedelta(hours=hours) if hours > 0 else default


def evaluate(
    stats: dict[str, Any], *, now: datetime, min_races: int = 1, min_form: float = 1.0,
    min_predictions: float = 1.0, min_stats: float = 0.8, max_age: timedelta = DEFAULT_MAX_FORM_AGE,
    require_predictions: bool = True, max_heartbeat_age: timedelta = DEFAULT_MAX_HEARTBEAT_AGE,
) -> list[str]:
    """Return failures; every provider-published race must have form and predictions.

    Runner-level feature sparsity is evaluated separately because debutants and
    lightly raced horses can truthfully have no historical form.  We never
    manufacture those unavailable features merely to make this gate green.
    """
    fails: list[str] = []
    n = stats["races"]
    if n < min_races:
        return [f"only {n} FormFav races stored for {stats['date']} (need >= {min_races})"]
    if stats["races_with_form"] / n < min_form:
        fails.append(f"form stored for {stats['races_with_form']}/{n} races (< {min_form:.0%})")
    if require_predictions and stats["races_with_predictions"] / n < min_predictions:
        fails.append(f"predictions stored for {stats['races_with_predictions']}/{n} races (< {min_predictions:.0%})")
    live = max(stats["runners"] - stats["scratched"], 0)
    if live == 0:
        fails.append("no runners stored")
    elif stats["runners_with_stats"] / live < min_stats:
        fails.append(f"runner stats on {stats['runners_with_stats']}/{live} runners (< {min_stats:.0%})")
    newest = _parse(stats.get("newest_form_update"))
    if newest is None or now - newest > max_age:
        fails.append(
            f"newest form update is {stats.get('newest_form_update')} (older than {max_age}): "
            f"more than one worker refresh cycle has been missed"
        )
    # Rows collected before the heartbeat existed carry no key: only a present-but-stale or
    # explicitly absent heartbeat fails.
    if "worker_heartbeat" in stats:
        heartbeat = _parse(stats.get("worker_heartbeat"))
        if heartbeat is None or now - heartbeat > max_heartbeat_age:
            fails.append(
                f"worker heartbeat is {stats.get('worker_heartbeat')} (older than {max_heartbeat_age}); worker may be down"
            )
    return fails


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", required=True)
    ap.add_argument("--countries", default="gb,ie")
    ap.add_argument("--min-races", type=int, default=1)
    args = ap.parse_args()
    if not (os.getenv("SUPABASE_URL") and _service_key()):
        print("[FORMFAV-READY] SKIP: no Supabase credentials on this machine; cannot pre-check. "
              "Step 5.6 still enforces FormFav coverage before scoring.", flush=True)
        return 0
    stats = collect(args.date, {c.strip().lower() for c in args.countries.split(",") if c.strip()})
    # Provider predictions are an isolated benchmark. They must never gate the
    # factual enrichment used by the governed morning sequence.
    fails = evaluate(
        stats,
        now=datetime.now(UTC),
        min_races=args.min_races,
        require_predictions=False,
        max_age=_hours_from_env("FORMFAV_READY_MAX_FORM_AGE_HOURS", DEFAULT_MAX_FORM_AGE),
    )
    benchmark_ready = bool(stats["races"]) and stats["races_with_predictions"] / stats["races"] >= 1.0
    print(json.dumps({
        "formfav_readiness": stats,
        "factual_ready": not fails,
        "prediction_benchmark_ready": benchmark_ready,
        "ready": not fails,
        "failures": fails,
    }, indent=2), flush=True)
    if fails:
        print("[FORMFAV-READY] NOT READY: " + "; ".join(fails), file=sys.stderr, flush=True)
        return 2
    print("[FORMFAV-READY] READY: FormFav data is stored and fresh; safe to capture RP.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
