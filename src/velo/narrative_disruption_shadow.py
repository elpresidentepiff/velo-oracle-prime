"""Shadow lane: Narrative Disruption Detector against each scored race.

`app/intelligence/narrative_disruption.py` identifies market stories (champion
return, local hero, media darling, breeding royalty) that may distort prices
away from fundamentals. Like `market_manipulation.py` before MANIP-SHADOW-01,
the module has sat on disk for months without a call path into
`score_race_velo_prime` — reaching only `/api/v1/predict`. This is
NARRATIVE-SHADOW-02.

The wiring mirrors `market_manipulation_shadow.py` exactly:

* The detector is called once per race against the scored rows.
* The race-level reading plus a per-runner block ride on each scorecard row
  as `narrative_disruption_shadow`.
* No field that touches Prime's score is read or written. Hard Law 3 is not
  touched. The detector's result is persisted to the new
  `narrative_disruption_shadow` table for Sigma/learning to measure.
* Any failure is caught and logged; the scorer never raises because of this
  module.
"""

from __future__ import annotations

import logging
import os
import re
import unicodedata
import urllib.request
from typing import Any

log = logging.getLogger(__name__)


def _norm_name(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\s*\([^)]*\)", "", text))


def _supabase_env() -> tuple[str, str] | None:
    url = (os.getenv("SUPABASE_URL") or "").rstrip("/")
    key = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY") or "").strip()
    if not url or not key:
        return None
    return url, key


def _commit_sha() -> str | None:
    for key in ("RAILWAY_GIT_COMMIT_SHA", "GIT_COMMIT_SHA", "COMMIT_SHA"):
        value = (os.getenv(key) or "").strip()
        if value:
            return value[:40]
    return None


def _run_date(race: dict) -> str | None:
    for key in ("date", "race_date", "run_date"):
        value = race.get(key)
        if value:
            return str(value)[:10]
    return None


def _coerce_runner_for_detector(row: dict) -> dict:
    """Shape a scored row into the dict the detector expects.

    The detector reads horse, trainer, odds, last_start_days, career_wins,
    prize_money. Missing fields are safe — the stub helpers fall back to zero.
    """
    try:
        odds = float(row.get("captured_odds_dec") or row.get("sp_dec") or row.get("odds") or 10.0)
    except (TypeError, ValueError):
        odds = 10.0
    return {
        "horse": row.get("horse"),
        "trainer": row.get("trainer") or "",
        "odds": odds,
        "last_start_days": int(row.get("days_since_last_run") or row.get("last_start_days") or 0),
        "career_wins": int(row.get("career_wins") or row.get("wins") or 0),
        "prize_money": int(row.get("career_earnings") or row.get("prize_money") or 0),
    }


def _coerce_race_for_detector(race: dict, runners_for_detector: list[dict]) -> dict:
    """The detector's race dict needs course, race_name, is_group_race, prize_money."""
    try:
        race_prize = int(race.get("race_prize") or race.get("prize_money") or race.get("total_prize") or 0)
    except (TypeError, ValueError):
        race_prize = 0
    is_group = bool(race.get("is_group_race") or race.get("group_race") or (race_prize > 250000))
    return {
        "race_id": race.get("race_id"),
        "race_name": race.get("race_name") or race.get("title") or "",
        "course": race.get("course") or race.get("meeting") or "",
        "is_group_race": is_group,
        "prize_money": race_prize,
        "runners": runners_for_detector,
    }


def detect_for_race(race: dict, scored_rows: list[dict]) -> dict[str, Any]:
    """Run the detector once per race. Returns a dict with the race-level
    reading plus a per-runner block keyed by horse name."""
    from app.intelligence.narrative_disruption import NarrativeDisruptionDetector

    if os.getenv("VELO_NARRATIVE_SHADOW_ENABLED", "1").strip() != "1":
        return {"status": "DISABLED", "story": None, "runners": []}

    runners_for_detector = [_coerce_runner_for_detector(r) for r in scored_rows]
    race_for_detector = _coerce_race_for_detector(race, runners_for_detector)

    detector = NarrativeDisruptionDetector()
    reading = detector.detect_market_story(race_for_detector)

    narrative_runners = {
        _norm_name(name) for name in (reading.get("narrative_runners") or []) if name
    }
    per_runner: list[dict] = []
    for row in scored_rows:
        key = _norm_name(row.get("horse"))
        on_narrative = key in narrative_runners
        per_runner.append(
            {
                "horse": row.get("horse"),
                "horse_id": row.get("horse_id"),
                "on_narrative": on_narrative,
                "story": reading.get("story") if on_narrative else None,
            }
        )
    return {
        "status": "OK",
        "story": reading.get("story"),
        "description": reading.get("description"),
        "disruption_risk": float(reading.get("disruption_risk") or 0.0),
        "confidence": float(reading.get("confidence") or 0.0),
        "market_bias": float(reading.get("market_bias") or 0.0),
        "contrarian_opportunity": bool(reading.get("contrarian_opportunity")),
        "analysis": reading.get("analysis"),
        "narrative_runner_count": len(narrative_runners),
        "runners": per_runner,
    }


def persist_rows(race: dict, reading: dict, scored_rows: list[dict], *, upsert: Any = None) -> dict[str, Any]:
    """One row per runner into `narrative_disruption_shadow`. Never raises."""
    run_date = _run_date(race)
    race_id = race.get("race_id")
    if not run_date or not race_id:
        return {"status": "SKIPPED_NO_LINEAGE", "written": 0}
    if reading.get("status") not in ("OK",):
        return {"status": "SKIPPED_NO_READING", "written": 0}

    by_horse = {_norm_name(r.get("horse")): r for r in reading.get("runners", [])}
    story = reading.get("story")
    disruption_risk = round(float(reading.get("disruption_risk") or 0.0), 4)
    confidence = round(float(reading.get("confidence") or 0.0), 4)
    market_bias = round(float(reading.get("market_bias") or 0.0), 4)
    contrarian = bool(reading.get("contrarian_opportunity"))
    description = reading.get("description")
    analysis = reading.get("analysis")
    commit = _commit_sha()

    rows: list[dict] = []
    for row in scored_rows:
        key = _norm_name(row.get("horse"))
        runner_reading = by_horse.get(key) or {}
        rows.append(
            {
                "run_date": run_date,
                "race_id": str(race_id),
                "horse_id": str(row.get("horse_id")) if row.get("horse_id") is not None else None,
                "horse": row.get("horse"),
                "story": story,
                "description": description,
                "disruption_risk": disruption_risk,
                "confidence": confidence,
                "market_bias": market_bias,
                "contrarian_opportunity": contrarian,
                "on_narrative": bool(runner_reading.get("on_narrative")),
                "analysis": analysis,
                "generated_from_commit": commit,
            }
        )
    if not rows:
        return {"status": "NO_ROWS", "written": 0}
    writer = upsert or _rest_upsert
    try:
        written = writer(rows)
    except Exception as exc:  # noqa: BLE001 - never stop scoring
        log.warning("Narrative disruption shadow persist failed: %s: %s", type(exc).__name__, exc)
        return {"status": "WRITE_ERROR", "written": 0, "error": f"{type(exc).__name__}: {exc}"[:200]}
    return {"status": "OK", "written": written}


def _rest_upsert(rows: list[dict]) -> int:
    env = _supabase_env()
    if env is None:
        return 0
    url, key = env
    import json

    req = urllib.request.Request(
        f"{url}/rest/v1/narrative_disruption_shadow?on_conflict=run_date,race_id,runner_key",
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
    race: dict, scored_rows: list[dict], *, persist: bool | None = None
) -> dict[str, Any]:
    """Side-effect: adds `narrative_disruption_shadow` to each row. Never raises."""
    try:
        reading = detect_for_race(race, scored_rows)
    except Exception as exc:  # noqa: BLE001
        log.warning("Narrative disruption shadow failed: %s: %s", type(exc).__name__, exc)
        reading = {"status": "ERROR", "story": None, "error": f"{type(exc).__name__}: {exc}"[:200], "runners": []}

    by_horse = {_norm_name(r.get("horse")): r for r in reading.get("runners", [])}
    for row in scored_rows:
        runner_reading = by_horse.get(_norm_name(row.get("horse")))
        row["narrative_disruption_shadow"] = {
            "status": reading.get("status"),
            "story": reading.get("story"),
            "disruption_risk": reading.get("disruption_risk", 0.0),
            "confidence": reading.get("confidence", 0.0),
            "on_narrative": bool((runner_reading or {}).get("on_narrative")),
            "contrarian_opportunity": bool(reading.get("contrarian_opportunity")),
        }

    should_persist = persist
    if should_persist is None:
        should_persist = (os.getenv("VELO_NARRATIVE_SHADOW_PERSIST") or "1").strip() == "1"
    if should_persist and reading.get("status") == "OK":
        try:
            persist_rows(race, reading, scored_rows)
        except Exception as exc:  # noqa: BLE001
            log.warning("Narrative disruption shadow persist outer failed: %s: %s", type(exc).__name__, exc)
    return reading
