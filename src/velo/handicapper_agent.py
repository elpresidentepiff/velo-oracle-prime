"""
Handicapper Agent — per-runner intent classification.

Reads official_handicap_ledger data + horse history to classify each runner
across 8 intent signals defined in docs/agent_zero/02_handicaps_intent_and_marks.md.

Outputs per runner:
  handicap_class: WELL_HANDICAPPED | REACTIVATION | MARK_PROTECTED | EXPOSED | NEUTRAL
  handicap_intent_score: int (count of active signals, 0–8)
  handicap_signals: dict of {signal_name: bool}

This module is PURE — no database access. Callers supply history lists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_CLASS_RE = re.compile(r"class\s*(\d)", re.IGNORECASE)
_GROUP_LISTED_RE = re.compile(r"group\s*([123])|listed|graded", re.IGNORECASE)

_NONFINISH = frozenset({"F", "U", "P", "RO", "BD", "SU", "REF", "WO"})

# Going strings that favour soft-ground specialists vs firm-ground types
_SOFT_GOING = frozenset({"soft", "heavy", "yielding", "good to soft"})
_FIRM_GOING = frozenset({"good to firm", "firm", "hard", "standard", "fast"})


def _class_rank(race_class: str | None) -> int | None:
    """Return numeric quality rank: 1=best (Group 1), higher=weaker. None if unknown."""
    if not race_class:
        return None
    m = _GROUP_LISTED_RE.search(race_class)
    if m:
        g = m.group(1)
        return int(g) if g else 4  # listed ≈ Group 4 quality
    m = _CLASS_RE.search(race_class)
    if m:
        return int(m.group(1)) + 4  # Class 1 → rank 5, Class 6 → rank 10
    return None


def _going_family(going: str | None) -> str:
    if not going:
        return "unknown"
    g = going.lower()
    for s in _SOFT_GOING:
        if s in g:
            return "soft"
    for s in _FIRM_GOING:
        if s in g:
            return "firm"
    return "good"


def _days_between(earlier: str, later: str) -> int | None:
    """Return days between two ISO date strings, or None on error."""
    try:
        from datetime import date
        d1 = date.fromisoformat(str(earlier)[:10])
        d2 = date.fromisoformat(str(later)[:10])
        return (d2 - d1).days
    except Exception:
        return None


@dataclass
class HandicapSignals:
    class_drop: bool = False
    surface_switch: bool = False
    jockey_upgrade: bool = False
    trip_change: bool = False
    return_from_break: bool = False
    multiple_runners: bool = False
    mark_compression: bool = False
    form_excuse: bool = False

    def score(self) -> int:
        return sum([
            self.class_drop, self.surface_switch, self.jockey_upgrade,
            self.trip_change, self.return_from_break, self.multiple_runners,
            self.mark_compression, self.form_excuse,
        ])

    def as_dict(self) -> dict[str, bool]:
        return {
            "class_drop": self.class_drop,
            "surface_switch": self.surface_switch,
            "jockey_upgrade": self.jockey_upgrade,
            "trip_change": self.trip_change,
            "return_from_break": self.return_from_break,
            "multiple_runners": self.multiple_runners,
            "mark_compression": self.mark_compression,
            "form_excuse": self.form_excuse,
        }


def _detect_signals(
    runner: dict[str, Any],
    ledger: dict[str, Any],
    history: list[dict[str, Any]],
    race_runners: list[dict[str, Any]],
    race_date: str,
) -> HandicapSignals:
    sig = HandicapSignals()

    today_class_rank = _class_rank(ledger.get("race_class"))
    today_dist = _float(ledger.get("distance_f") or runner.get("distance_f"))
    today_going_fam = _going_family(ledger.get("going") or runner.get("going"))
    today_surface = str(ledger.get("surface") or runner.get("surface") or "").lower()
    today_jockey = str(runner.get("jockey") or "").strip()
    today_claim = _int(ledger.get("jockey_claim_lbs"))  # 0 = professional
    today_or = _int(ledger.get("official_rating"))
    band_lower = _int(ledger.get("rating_band_lower"))
    out_of_handicap = ledger.get("out_of_handicap") is True

    last = history[0] if history else None

    # ── Signal 1: Class Drop ─────────────────────────────────────────────────
    if last and today_class_rank is not None:
        last_rank = _class_rank(last.get("race_class"))
        if last_rank is not None and today_class_rank > last_rank:
            sig.class_drop = True

    # ── Signal 2: Surface Switch ─────────────────────────────────────────────
    if last:
        last_surface = str(last.get("race_type") or last.get("surface") or "").lower()
        aw_set = {"all-weather", "aw", "polytrack", "tapeta", "fibresand"}
        today_is_aw = today_surface in aw_set or "all-weather" in today_surface
        last_is_aw = last_surface in aw_set or "all-weather" in last_surface
        if today_is_aw != last_is_aw:
            sig.surface_switch = True

    # ── Signal 3: Jockey Upgrade ─────────────────────────────────────────────
    if last:
        last_claim = _int(last.get("jockey_claim"))  # may be absent
        last_jockey = str(last.get("jockey") or "").strip()
        # upgrade = moving from claimer to professional
        if last_claim and today_claim == 0:
            sig.jockey_upgrade = True
        # or first_choice_jockey_flag explicitly set
        if runner.get("first_choice_jockey_flag") is True:
            sig.jockey_upgrade = True
        # or retained top jockey after poor run
        if today_jockey and last_jockey and today_jockey != last_jockey:
            # changed jockey — could be upgrade; mark as signal if today has no claim
            if today_claim == 0 and last_jockey:
                sig.jockey_upgrade = True

    # ── Signal 4: Trip / Distance Change ─────────────────────────────────────
    if last and today_dist is not None:
        last_dist = _float(last.get("distance_f"))
        if last_dist is not None and abs(today_dist - last_dist) >= 1.0:
            sig.trip_change = True

    # ── Signal 5: Return from Break (Yard Timing) ────────────────────────────
    if last:
        days = _days_between(str(last.get("run_date", "")), race_date)
        if days is not None and days >= 60:
            sig.return_from_break = True

    # ── Signal 6: Multiple Runners (same trainer in race) ────────────────────
    trainer = str(runner.get("trainer") or runner.get("trainer_id") or "").strip()
    if trainer:
        same_stable = sum(
            1 for r in race_runners
            if str(r.get("trainer") or r.get("trainer_id") or "").strip() == trainer
        )
        if same_stable >= 2:
            sig.multiple_runners = True

    # ── Signal 7: Mark Compression (at or near floor) ────────────────────────
    if out_of_handicap:
        sig.mark_compression = True
    elif today_or is not None and band_lower is not None:
        if (today_or - band_lower) <= 5:
            sig.mark_compression = True

    # ── Signal 8: Recent Form Excuse ─────────────────────────────────────────
    if last:
        last_pos = str(last.get("position") or "").strip().upper()
        if last_pos in _NONFINISH:
            sig.form_excuse = True
        else:
            # going excuse: ran on soft when firm-preference or vice versa
            last_going_fam = _going_family(last.get("going"))
            # a rough proxy: horse's best OR was on firm, last run was on soft
            best_or_hist = max((h.get("official_rating") or 0 for h in history), default=0)
            if best_or_hist and today_or:
                or_gap = best_or_hist - today_or
                if or_gap >= 10 and last_going_fam != today_going_fam:
                    sig.form_excuse = True  # ran below best on wrong ground

    return sig


def _classify(
    sig: HandicapSignals,
    ledger: dict[str, Any],
    history: list[dict[str, Any]],
) -> str:
    score = sig.score()
    out_of_handicap = ledger.get("out_of_handicap") is True
    band_lower = _int(ledger.get("rating_band_lower"))
    today_or = _int(ledger.get("official_rating"))
    mark_near_floor = (
        out_of_handicap
        or (today_or is not None and band_lower is not None and (today_or - band_lower) <= 5)
    )

    if score == 0:
        return "NEUTRAL"

    if score >= 2:
        if mark_near_floor:
            return "WELL_HANDICAPPED"
        if sig.return_from_break and (sig.jockey_upgrade or sig.class_drop):
            return "REACTIVATION"
        if score >= 3:
            return "WELL_HANDICAPPED"

    # Mark protection: running over wrong conditions repeatedly
    if history and len(history) >= 3:
        non_completions = sum(
            1 for h in history[:3]
            if str(h.get("position") or "").upper() in _NONFINISH
        )
        if non_completions == 0 and sig.surface_switch and sig.trip_change:
            return "MARK_PROTECTED"

    # Exposed: OR dropped since last win, no recent wins
    if history:
        wins = [h for h in history if h.get("is_win")]
        last_win_or = wins[0].get("official_rating") if wins else None
        if last_win_or and today_or and today_or > last_win_or + 5:
            return "EXPOSED"

    return "NEUTRAL"


def classify_runner(
    runner: dict[str, Any],
    ledger: dict[str, Any],
    history: list[dict[str, Any]],
    race_runners: list[dict[str, Any]],
    race_date: str,
) -> dict[str, Any]:
    """
    Classify a single runner.

    Args:
        runner: Runner dict from normalised racecard.
        ledger: Matching official_handicap_ledger row (may be {}).
        history: Last N racing_horse_runs rows, sorted recent-first.
        race_runners: All runners in this race (for multiple_runners signal).
        race_date: ISO date string "YYYY-MM-DD".

    Returns:
        Dict with handicap_class, handicap_intent_score, handicap_signals.
    """
    sig = _detect_signals(runner, ledger, history, race_runners, race_date)
    cls = _classify(sig, ledger, history)
    return {
        "handicap_class": cls,
        "handicap_intent_score": sig.score(),
        "handicap_signals": sig.as_dict(),
    }


def classify_race(
    race: dict[str, Any],
    ledger_rows: list[dict[str, Any]],
    history_map: dict[str, list[dict[str, Any]]],
    race_date: str,
) -> dict[str, dict[str, Any]]:
    """
    Classify all runners in a race.

    Args:
        race: Normalised race dict (with race["runners"] list).
        ledger_rows: All official_handicap_ledger rows for this race date.
        history_map: {horse_id: [runs...]} pre-fetched for all horses.
        race_date: ISO date string.

    Returns:
        {horse_id: classification_dict}
    """
    ledger_by_horse = {
        str(row.get("horse_id") or ""): row
        for row in ledger_rows
        if str(row.get("race_id") or "") == str(race.get("race_id") or "")
    }
    runners = race.get("runners") or []
    result: dict[str, dict[str, Any]] = {}
    for runner in runners:
        horse_id = str(runner.get("horse_id") or "")
        ledger = ledger_by_horse.get(horse_id, {})
        history = history_map.get(horse_id, [])
        result[horse_id] = classify_runner(runner, ledger, history, runners, race_date)
    return result


def _float(v: Any) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _int(v: Any) -> int | None:
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None
