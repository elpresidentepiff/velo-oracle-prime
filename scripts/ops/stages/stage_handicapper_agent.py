"""
Stage S28b — Handicapper Agent classification.

Runs after official_handicap_ledger (S27).  Loads recent horse_runs from
Supabase, classifies every runner via HandicapperAgent, and annotates the
scored tuple list in-place with:
  preds[i]["handicap_class"]
  preds[i]["handicap_intent_score"]
  preds[i]["handicap_signals"]

FAIL-CLOSED: any error leaves scored unchanged.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

_HISTORY_RUNS = 5  # most-recent N runs to load per horse
_HISTORY_DAYS = 365  # only fetch runs within last year


def run_handicapper_agent(
    scored: list[tuple],
    normalized: list[dict],
    ledger_rows: list[dict],
    date_str: str,
    db: Any,
) -> dict[str, Any]:
    """
    Annotate scored race verdicts with handicapper classifications.

    Args:
        scored:       List of (race, preds, tier, reasons) tuples from scoring loop.
        normalized:   Normalised race list (used to build ledger rows if ledger_rows is empty).
        ledger_rows:  Official handicap ledger rows already built this session.
        date_str:     Race date "YYYY-MM-DD".
        db:           Supabase client (or None — will skip history fetch and use empty history).

    Returns:
        Dict with annotated/skipped counts.
    """
    try:
        from src.velo.handicapper_agent import classify_runner
        from src.velo.official_handicap_ledger import build_rows as _build_ledger_rows
    except Exception as e:
        log.warning("HandicapperAgent import failed: %s", e)
        return {"annotated": 0, "skipped": 0, "error": str(e)}

    # Build ledger index by (race_id, horse_id)
    if not ledger_rows:
        try:
            ledger_rows = _build_ledger_rows(normalized, race_date=date_str, code_sha="live")
        except Exception as e:
            log.warning("HandicapperAgent: could not build ledger rows: %s", e)
            ledger_rows = []

    ledger_idx: dict[tuple[str, str], dict] = {
        (str(row.get("race_id") or ""), str(row.get("horse_id") or "")): row
        for row in ledger_rows
    }

    # Collect all horse_ids in today's card
    all_horse_ids: set[str] = set()
    for race, preds, _, _ in scored:
        for pred in preds:
            hid = str(pred.get("horse_id") or "")
            if hid:
                all_horse_ids.add(hid)

    # Fetch horse history from Supabase (best-effort)
    history_map: dict[str, list[dict]] = {}
    if db and all_horse_ids:
        try:
            resp = (
                db.table("racing_horse_runs")
                .select("horse_id,run_date,official_rating,position,race_class,jockey,going,distance_f,race_type,surface,is_win")
                .in_("horse_id", list(all_horse_ids))
                .lt("run_date", date_str)
                .order("run_date", desc=True)
                .limit(_HISTORY_RUNS * len(all_horse_ids))
                .execute()
            )
            rows = resp.data or []
            for row in rows:
                hid = str(row.get("horse_id") or "")
                if hid not in history_map:
                    history_map[hid] = []
                if len(history_map[hid]) < _HISTORY_RUNS:
                    history_map[hid].append(row)
        except Exception as e:
            log.warning("HandicapperAgent: history fetch failed: %s — using empty history", e)

    # Compute pace_scenario_flag per race using SSM module
    pace_by_race: dict[str, str] = {}
    try:
        from src.modules.ssm import SectionalSpeedMatrix
        _ssm = SectionalSpeedMatrix()
        for race, _preds, _, _ in scored:
            race_id = str(race.get("race_id") or "")
            runners = race.get("runners") or []
            # Annotate each runner with front_runner_flag before SSM analysis
            # (feature_engineering already derives it; replicate here for SSM)
            ssm_runners = []
            for r in runners:
                from src.feature_engineering import _derive_front_runner_flag
                ssm_runners.append({**r, "front_runner_flag": _derive_front_runner_flag(r)})
            pace_result = _ssm.analyze_pace(ssm_runners, race)
            scenario = pace_result.get("pace_scenario", "UNKNOWN")
            # Normalize to dashboard-friendly label
            label_map = {
                "HOT_PACE": "CONTESTED",
                "LONE_SPEED": "LONE_LEADER",
                "SLOW_PACE": "SLOW_BURN",
                "MODERATE_PACE": "NEUTRAL_PACE",
            }
            pace_by_race[race_id] = label_map.get(scenario, scenario)
    except Exception as _ssm_err:
        log.warning("HandicapperAgent: SSM pace_scenario_flag failed: %s", _ssm_err)

    annotated = 0
    skipped = 0

    for race, preds, _tier, _reasons in scored:
        race_id = str(race.get("race_id") or "")
        race_runners = race.get("runners") or []

        for pred in preds:
            horse_id = str(pred.get("horse_id") or "")
            if not horse_id:
                skipped += 1
                continue
            ledger = ledger_idx.get((race_id, horse_id), {})
            history = history_map.get(horse_id, [])

            # Find the runner dict for this pred
            runner = next(
                (r for r in race_runners if str(r.get("horse_id") or "") == horse_id),
                pred,  # fall back to pred dict if no matching runner
            )

            try:
                classification = classify_runner(runner, ledger, history, race_runners, date_str)
                pred["handicap_class"] = classification["handicap_class"]
                pred["handicap_intent_score"] = classification["handicap_intent_score"]
                pred["handicap_signals"] = classification["handicap_signals"]
                pred["pace_scenario_flag"] = pace_by_race.get(race_id, "UNKNOWN")
                annotated += 1
            except Exception as e:
                log.warning("HandicapperAgent classify_runner failed horse=%s: %s", horse_id, e)
                skipped += 1

    print(
        f"  Handicapper Agent: annotated={annotated} skipped={skipped} "
        f"horses_with_history={len(history_map)} "
        f"shadow-only"
    )
    return {"annotated": annotated, "skipped": skipped}
