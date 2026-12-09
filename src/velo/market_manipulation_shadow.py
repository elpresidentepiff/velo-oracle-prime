"""Shadow lane: Market Manipulation Detector against pre-off market snapshots.

`app/intelligence/market_manipulation.py` has existed since the earliest intelligence modules
but only reaches the `/api/v1/predict` route. On the brain's call graph it is LOW blast radius
with four callers, none of them inside `score_race_velo_prime`. The repo's own README describes
VÉLØ as an "Autonomous Behavioral Prediction Engine", but the humanising layer (narrative
disruption, market manipulation, cognitive trap firewall, confidence governor) does not touch
the daily picks.

This module wires the manipulation detector into Prime's scoring lane as a SHADOW signal:

* It reads the pre-off `formfav_market_snapshots` rows for the race, builds an odds history per
  runner, and runs `MarketManipulationDetector.detect_suspicious_moves`.
* The result rides on the scorecard row as `market_manipulation_shadow`.
* It does not change `velo_prime_prob`, `decision_tier`, `assigned_product`,
  `confidence_level`, `active_components` or any other scoring field.
* It is wrapped in a single try/except so a failure can never stop scoring.

Hard Law 3 (live model weights frozen) is not touched. Hard Law 2 (no live staking) is not
touched. The detector's output is persisted to `market_manipulation_shadow` for Sigma/learning
once there is a sample worth measuring.
"""

from __future__ import annotations

import logging
import os
import re
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any

log = logging.getLogger(__name__)

# How far back from the off we'll fetch market snapshots. The detector itself only uses the
# relative shape, but a hard upper bound keeps the REST call cheap.
LOOKBACK_MINUTES = 180
# Minimum snapshots per runner before we try to detect anything. Below this the detector
# returns a zero-confidence "insufficient data" reading.
MIN_SNAPSHOTS = 3


def _norm_name(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\s*\([^)]*\)", "", text))


def _ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in src/velo/market_manipulation_shadow.py')
        return None
    return parsed if parsed.tzinfo else None


def _supabase_env() -> tuple[str, str] | None:
    url = (os.getenv("SUPABASE_URL") or "").rstrip("/")
    key = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY") or "").strip()
    if not url or not key:
        return None
    return url, key


def _rest_get(path: str, timeout: int = 30) -> list[dict]:
    env = _supabase_env()
    if env is None:
        return []
    url, key = env
    req = urllib.request.Request(
        f"{url}/rest/v1/{path}",
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        import json

        return json.loads(resp.read().decode("utf-8"))


def _resolve_provider_race_key(race: dict) -> str | None:
    """Prefer an explicit key, else build the standard `formfav:<country>:<date>:<slug>:r<n>`."""
    for key in ("provider_race_key", "formfav_race_key"):
        value = race.get(key)
        if value:
            return str(value)
    date = str(race.get("date") or race.get("race_date") or "")
    country = str(race.get("country") or race.get("region") or "gb").lower()
    slug = str(race.get("meeting_slug") or race.get("course_slug") or race.get("course") or "").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", slug).strip("_")
    race_no = race.get("race_number") or race.get("race_no") or race.get("number")
    if not (date and slug and race_no):
        return None
    try:
        race_no_int = int(race_no)
    except (TypeError, ValueError):
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in src/velo/market_manipulation_shadow.py')
        return None
    return f"formfav:{country}:{date}:{slug}:r{race_no_int}"


def fetch_odds_history(
    provider_race_key: str,
    off_time: datetime | None,
    fetch: Any = _rest_get,
) -> list[dict]:
    """Pre-off market snapshots for the race, newest last. An empty list is a valid result."""
    if not provider_race_key:
        return []
    enc = urllib.parse.quote(provider_race_key, safe="")
    path = (
        f"formfav_market_snapshots?provider_race_key=eq.{enc}"
        f"&select=captured_at,horse_name,runner_number,best_win"
        f"&order=captured_at.asc&limit=4000"
    )
    rows = fetch(path)
    if not rows:
        return []
    cutoff = off_time - timedelta(minutes=LOOKBACK_MINUTES) if off_time else None
    kept: list[dict] = []
    for row in rows:
        captured = _ts(row.get("captured_at"))
        if captured is None:
            continue
        if off_time is not None and captured >= off_time:
            continue
        if cutoff is not None and captured < cutoff:
            continue
        kept.append(row)
    return kept


def odds_history_for_runner(snapshots: list[dict], runner_key: str, off_time: datetime | None) -> list[dict]:
    """The detector expects ``[{odds, minutes_to_race, volume}]`` in time order."""
    out: list[dict] = []
    for snapshot in snapshots:
        if _norm_name(snapshot.get("horse_name")) != runner_key:
            continue
        try:
            price = float(snapshot.get("best_win") or 0)
        except (TypeError, ValueError):
            import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in src/velo/market_manipulation_shadow.py')
            continue
        if price <= 1.0:
            continue
        captured = _ts(snapshot.get("captured_at"))
        minutes_to_race = None
        if off_time is not None and captured is not None:
            minutes_to_race = max(0.0, (off_time - captured).total_seconds() / 60.0)
        # The detector uses `volume` only to detect steam moves; we do not have per-snapshot
        # volume in formfav_market_snapshots, so we pass a constant. That makes the detector's
        # volume-based steam-move pattern effectively inactive (confirmed below), but the other
        # three patterns still work.
        out.append(
            {"odds": price, "minutes_to_race": minutes_to_race if minutes_to_race is not None else 60, "volume": 100}
        )
    return out


def _off_time(race: dict) -> datetime | None:
    for key in ("off_time_utc", "start_time", "off_time", "scheduled_off"):
        value = race.get(key)
        if not value:
            continue
        parsed = _ts(value)
        if parsed is not None:
            return parsed
    return None


def detect_for_race(race: dict, scored_rows: list[dict], *, fetch: Any = _rest_get) -> dict[str, Any]:
    """Run the detector over each scored runner. Pure of return — never raises past this boundary.

    Returns ``{"status": "OK"|"NO_SNAPSHOTS"|"DISABLED"|"ERROR", "runners": [...], ...}``.
    """
    from app.intelligence.market_manipulation import MarketManipulationDetector

    if os.getenv("VELO_MANIPULATION_SHADOW_ENABLED", "1").strip() != "1":
        return {"status": "DISABLED", "runners": []}
    provider_race_key = _resolve_provider_race_key(race)
    if not provider_race_key:
        return {"status": "NO_PROVIDER_KEY", "runners": []}
    off_time = _off_time(race)

    snapshots = fetch_odds_history(provider_race_key, off_time, fetch=fetch)
    if not snapshots:
        return {"status": "NO_SNAPSHOTS", "provider_race_key": provider_race_key, "runners": []}

    detector = MarketManipulationDetector()
    runner_out: list[dict] = []
    for row in scored_rows:
        runner_key = _norm_name(row.get("horse"))
        if not runner_key:
            continue
        history = odds_history_for_runner(snapshots, runner_key, off_time)
        if len(history) < MIN_SNAPSHOTS:
            runner_out.append(
                {
                    "horse": row.get("horse"),
                    "horse_id": row.get("horse_id"),
                    "flag": False,
                    "confidence": 0.0,
                    "pattern": None,
                    "snapshot_count": len(history),
                    "status": "INSUFFICIENT_SNAPSHOTS",
                }
            )
            continue
        reading = detector.detect_suspicious_moves(history)
        runner_out.append(
            {
                "horse": row.get("horse"),
                "horse_id": row.get("horse_id"),
                "flag": bool(reading.get("flag")),
                "confidence": float(reading.get("confidence") or 0.0),
                "pattern": reading.get("pattern"),
                "risk_level": reading.get("risk_level"),
                "recommended_action": reading.get("recommended_action"),
                "snapshot_count": len(history),
                "status": "OK",
            }
        )
    return {
        "status": "OK",
        "provider_race_key": provider_race_key,
        "off_time_utc": off_time.isoformat() if off_time else None,
        "snapshot_count": len(snapshots),
        "runners": runner_out,
    }


def _run_date(race: dict) -> str | None:
    for key in ("date", "race_date", "run_date"):
        value = race.get(key)
        if value:
            return str(value)[:10]
    return None


def _commit_sha() -> str | None:
    for key in ("RAILWAY_GIT_COMMIT_SHA", "GIT_COMMIT_SHA", "COMMIT_SHA"):
        value = (os.getenv(key) or "").strip()
        if value:
            return value[:40]
    return None


def persist_rows(race: dict, reading: dict, scored_rows: list[dict], *, upsert: Any = None) -> dict[str, Any]:
    """Upsert one row per runner into `market_manipulation_shadow`. Never raises.

    `upsert` is injected in tests; in production it POSTs to Supabase REST.
    """
    run_date = _run_date(race)
    race_id = race.get("race_id")
    if not run_date or not race_id:
        return {"status": "SKIPPED_NO_LINEAGE", "written": 0}

    by_horse = {_norm_name(r.get("horse")): r for r in reading.get("runners", [])}
    rows: list[dict] = []
    for row in scored_rows:
        key = _norm_name(row.get("horse"))
        runner_reading = by_horse.get(key)
        payload = {
            "run_date": run_date,
            "race_id": str(race_id),
            "runner_key": f"{race_id}__{_norm_name(row.get('horse'))}",
            "horse_id": str(row.get("horse_id")) if row.get("horse_id") is not None else None,
            "horse": row.get("horse"),
            "provider_race_key": reading.get("provider_race_key"),
            "off_time_utc": reading.get("off_time_utc"),
            "snapshot_count": int((runner_reading or {}).get("snapshot_count") or 0),
            "status": (runner_reading or {}).get("status") or reading.get("status") or "NO_READING",
            "flag": bool((runner_reading or {}).get("flag") or False),
            "confidence": round(float((runner_reading or {}).get("confidence") or 0.0), 4),
            "pattern": (runner_reading or {}).get("pattern"),
            "risk_level": (runner_reading or {}).get("risk_level"),
            "recommended_action": (runner_reading or {}).get("recommended_action"),
            "generated_from_commit": _commit_sha(),
        }
        rows.append(payload)
    if not rows:
        return {"status": "NO_ROWS", "written": 0}
    writer = upsert or _rest_upsert
    try:
        written = writer(rows)
    except Exception as exc:  # noqa: BLE001 - persistence failures never stop scoring
        log.warning("Market manipulation shadow persist failed: %s: %s", type(exc).__name__, exc)
        return {"status": "WRITE_ERROR", "written": 0, "error": f"{type(exc).__name__}: {exc}"[:200]}
    return {"status": "OK", "written": written}


def _rest_upsert(rows: list[dict]) -> int:
    env = _supabase_env()
    if env is None:
        return 0
    url, key = env
    import json

    req = urllib.request.Request(
        f"{url}/rest/v1/market_manipulation_shadow?on_conflict=run_date,race_id,runner_key",
        data=json.dumps(rows, default=str).encode(),
        method="POST",
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
    )
    with urllib.request.urlopen(req, timeout=30):
        return len(rows)


def attach_to_scorecard_rows(
    race: dict, scored_rows: list[dict], *, fetch: Any = _rest_get, persist: bool | None = None
) -> dict[str, Any]:
    """Side-effect: adds `market_manipulation_shadow` to each row. Never raises.

    Returns the race-level reading for the caller's own persistence/logging. When `persist` is
    True (or `VELO_MANIPULATION_SHADOW_PERSIST=1` and None), rows are also upserted to Supabase.
    """
    try:
        reading = detect_for_race(race, scored_rows, fetch=fetch)
    except Exception as exc:  # noqa: BLE001 - shadow lane must never stop scoring
        log.warning("Market manipulation shadow failed: %s: %s", type(exc).__name__, exc)
        reading = {"status": "ERROR", "error": f"{type(exc).__name__}: {exc}"[:200], "runners": []}

    by_horse = {_norm_name(r.get("horse")): r for r in reading.get("runners", [])}
    for row in scored_rows:
        runner_reading = by_horse.get(_norm_name(row.get("horse")))
        if runner_reading is None:
            row["market_manipulation_shadow"] = {
                "status": reading.get("status"),
                "flag": False,
                "confidence": 0.0,
                "pattern": None,
            }
        else:
            row["market_manipulation_shadow"] = {
                "status": runner_reading.get("status", "OK"),
                "flag": runner_reading.get("flag", False),
                "confidence": runner_reading.get("confidence", 0.0),
                "pattern": runner_reading.get("pattern"),
                "risk_level": runner_reading.get("risk_level"),
                "snapshot_count": runner_reading.get("snapshot_count", 0),
            }

    should_persist = persist
    if should_persist is None:
        should_persist = (os.getenv("VELO_MANIPULATION_SHADOW_PERSIST") or "1").strip() == "1"
    if should_persist and reading.get("status") in ("OK", "INSUFFICIENT_SNAPSHOTS", "NO_SNAPSHOTS"):
        try:
            persist_rows(race, reading, scored_rows)
        except Exception as exc:  # noqa: BLE001 - persistence never stops scoring
            log.warning("Market manipulation shadow persist outer failed: %s: %s", type(exc).__name__, exc)
    return reading
