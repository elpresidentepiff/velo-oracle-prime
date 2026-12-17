"""Admission checks for dated, independently timestamped prediction evidence."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

TRUTH_VERSION = "CANONICAL_TRUTH_V3_PREOFF"


def _instant(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.utcoffset() is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def preoff_block(date: str, generated_at: Any, scheduled_off: Any, actual_off: Any = None) -> str | None:
    """Use the earlier known off; a missing or naive timestamp never passes."""
    generated = _instant(generated_at)
    scheduled = _instant(scheduled_off)
    if generated is None:
        return "PREDICTION_TIMESTAMP_UNVERIFIED"
    if scheduled is None or scheduled.astimezone(ZoneInfo("Europe/London")).date().isoformat() != date:
        return "RACE_OFF_TIMESTAMP_UNVERIFIED"
    actual = _instant(actual_off)
    if actual_off and (
        actual is None or actual.astimezone(ZoneInfo("Europe/London")).date().isoformat() != date
    ):
        return "RACE_OFF_TIMESTAMP_UNVERIFIED"
    cutoff = min(scheduled, actual) if actual is not None else scheduled
    return "PREDICTION_NOT_STRICTLY_PRE_OFF" if generated >= cutoff else None


def governed_performance_row(row: dict) -> bool:
    """Do not trust eligibility booleans written before timestamp checks existed."""
    return (
        row.get("truth_contract_version") == TRUTH_VERSION
        and str(row.get("official_evaluation_eligible")).lower() == "true"
        and str(row.get("settlement_status")).upper() == "SETTLED"
        and bool(row.get("horse_id"))
        and str(row.get("subject_is_non_runner")).lower() != "true"
        and str(row.get("result_position") or "").upper() not in {"NR", "WD", "NON-RUNNER"}
    )
