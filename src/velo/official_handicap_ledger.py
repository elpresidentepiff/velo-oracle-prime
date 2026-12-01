"""Append-only, time-safe Official Handicap Ledger.

The ledger records published race-rule facts available before a race.  It is not
a model: it never produces ability estimates, probabilities, selections, or
trainer-intent labels, and it cannot write back to Prime.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.velo.rich_context_comment_intelligence import resolve_race_off_time_utc

SCHEMA_VERSION = "official_handicap_ledger_v1"
SOURCE_CONTRACT = "canonical_racecard_facts_before_off"
_RATING_BAND_RE = re.compile(r"(?<!\d)(\d{1,3})\s*(?:-|to)\s*(\d{1,3})(?!\d)", re.IGNORECASE)
_ST_LB_RE = re.compile(r"^(\d{1,2})\s*[- ]\s*(\d{1,2})$")


def _utc(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else None


def _int(value: Any) -> int | None:
    if value in (None, "", "-", "–", "N/A", "n/a") or isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else None


def _weight_lbs(value: Any) -> int | None:
    """Accept pounds or a published ``stones-pounds`` weight; never default."""
    if value in (None, "", "-", "–") or isinstance(value, bool):
        return None
    match = _ST_LB_RE.fullmatch(str(value).strip())
    if match:
        stones, pounds = int(match.group(1)), int(match.group(2))
        return stones * 14 + pounds if 0 <= pounds < 14 else None
    return _int(value)


def _rating_band(value: Any) -> tuple[int | None, int | None]:
    match = _RATING_BAND_RE.search(str(value or ""))
    if not match:
        return None, None
    lower, upper = int(match.group(1)), int(match.group(2))
    return (lower, upper) if lower <= upper else (None, None)


def _is_handicap(race: Mapping[str, Any]) -> bool:
    if isinstance(race.get("is_handicap"), bool):
        return bool(race["is_handicap"])
    text = " ".join(str(race.get(key) or "") for key in ("race_name", "race_title", "type", "race_type")).casefold()
    return any(marker in text for marker in ("handicap", " hcap", "h'cap", "nursery"))


def _sha256(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def _allowance(runner: Mapping[str, Any], *keys: str) -> int | None:
    for mapping in (runner, runner.get("_raw") if isinstance(runner.get("_raw"), Mapping) else {}):
        for key in keys:
            value = _int(mapping.get(key))
            if value is not None:
                return value
    return None


def build_runner_row(*, race: Mapping[str, Any], runner: Mapping[str, Any], race_date: str, code_sha: str, source_fallback: str = "canonical_racecard") -> dict[str, Any]:
    """Build one immutable factual row; supplied race/runner mappings are unchanged."""
    race_id = str(race.get("race_id") or "").strip()
    horse_id = str(runner.get("horse_id") or "").strip()
    captured_at = _utc(
        race.get("fetch_timestamp")
        or race.get("source_captured_at")
        or race.get("captured_at")
    )
    off_time = resolve_race_off_time_utc(dict(race))
    captured_pre_off = bool(captured_at and off_time and captured_at < off_time)
    official_rating = _int(
        runner.get("official_rating")
        if runner.get("official_rating") is not None
        else runner.get("current_or")
        if runner.get("current_or") is not None
        else runner.get("or")
    )
    rating_band_raw = race.get("rating_band")
    rating_band_lower, rating_band_upper = _rating_band(rating_band_raw)
    carried_weight_lbs = _weight_lbs(runner.get("weight_lbs") if runner.get("weight_lbs") is not None else runner.get("wgt"))
    field_weights = [_weight_lbs(item.get("weight_lbs") if item.get("weight_lbs") is not None else item.get("wgt")) for item in (race.get("runners") or [])]
    top_weight_lbs = max((weight for weight in field_weights if weight is not None), default=None)
    pounds_from_top = top_weight_lbs - carried_weight_lbs if top_weight_lbs is not None and carried_weight_lbs is not None else None
    is_handicap = _is_handicap(race)
    out_of_handicap = official_rating < rating_band_lower if is_handicap and official_rating is not None and rating_band_lower is not None else None
    above_rating_band = official_rating > rating_band_upper if is_handicap and official_rating is not None and rating_band_upper is not None else None
    wfa_allowance_lbs = _allowance(runner, "wfa_allowance_lbs", "wfa_allowance", "weight_for_age_allowance")
    jockey_claim_lbs = _allowance(runner, "jockey_claim_lbs", "jockey_claim", "claim")
    penalty_lbs = _allowance(runner, "penalty_lbs", "penalty")
    coverage = {
        "canonical_identity": bool(race_id and horse_id), "source_captured_at": captured_at is not None,
        "race_off_time_utc": off_time is not None, "captured_pre_off": captured_pre_off,
        "official_rating": official_rating is not None, "rating_band": rating_band_lower is not None and rating_band_upper is not None,
        "carried_weight_lbs": carried_weight_lbs is not None, "top_weight_lbs": top_weight_lbs is not None,
        "race_conditions": bool(race.get("race_name") or race.get("race_title")),
        "wfa_allowance_lbs": wfa_allowance_lbs is not None, "jockey_claim_lbs": jockey_claim_lbs is not None,
        "penalty_lbs": penalty_lbs is not None,
    }
    missing = [key for key, present in coverage.items() if not present]
    source = str(race.get("source") or race.get("racecard_source") or source_fallback or "unknown")
    provenance = {
        "source_contract": SOURCE_CONTRACT, "source": source,
        "source_captured_at": captured_at.isoformat() if captured_at else None,
        "race_off_time_utc": off_time.isoformat() if off_time else None,
        "raw_source_url": race.get("_rp_source_url") or race.get("source_url"),
        "raw_source_sha256": race.get("html_sha256") or race.get("source_sha256"),
        "schema_version": SCHEMA_VERSION,
    }
    immutable_input = {"race_date": race_date, "race_id": race_id, "horse_id": horse_id, "official_rating": official_rating, "rating_band": rating_band_raw, "carried_weight_lbs": carried_weight_lbs, "top_weight_lbs": top_weight_lbs, "wfa_allowance_lbs": wfa_allowance_lbs, "jockey_claim_lbs": jockey_claim_lbs, "penalty_lbs": penalty_lbs, "provenance": provenance}
    return {
        "race_date": race_date, "race_id": race_id, "horse_id": horse_id,
        "horse_name": str(runner.get("horse_name") or runner.get("horse") or "").strip() or None,
        "ledger_schema_version": SCHEMA_VERSION, "input_sha256": _sha256(immutable_input),
        "source": source, "source_captured_at": captured_at.isoformat() if captured_at else None,
        "race_off_time_utc": off_time.isoformat() if off_time else None, "captured_pre_off": captured_pre_off,
        "coverage_status": "COMPLETE" if not missing else "PARTIAL", "missing_fields": missing, "field_coverage": coverage,
        "official_rating": official_rating, "rating_band_raw": str(rating_band_raw) if rating_band_raw not in (None, "") else None,
        "rating_band_lower": rating_band_lower, "rating_band_upper": rating_band_upper, "is_handicap": is_handicap,
        "carried_weight_lbs": carried_weight_lbs, "top_weight_lbs": top_weight_lbs, "pounds_from_top": pounds_from_top,
        "out_of_handicap": out_of_handicap, "above_rating_band": above_rating_band,
        "wfa_allowance_lbs": wfa_allowance_lbs, "jockey_claim_lbs": jockey_claim_lbs, "penalty_lbs": penalty_lbs,
        "race_class": str(race.get("race_class") or race.get("class") or "").strip() or None,
        "race_type": str(race.get("type") or race.get("race_type") or "").strip() or None,
        "course": str(race.get("course") or "").strip() or None, "course_id": str(race.get("course_id") or "").strip() or None,
        "distance_f": str(race.get("distance_f") or "").strip() or None, "going": str(race.get("going") or "").strip() or None,
        "surface": str(race.get("surface") or "").strip() or None, "field_size": _int(race.get("field_size")) or len(race.get("runners") or []),
        "provenance": provenance, "code_sha": code_sha or "unknown", "production_influence": False, "paper_sim_only": True,
    }


def build_rows(races: Iterable[Mapping[str, Any]], *, race_date: str, code_sha: str, source_fallback: str = "canonical_racecard") -> list[dict[str, Any]]:
    return [build_runner_row(race=race, runner=runner, race_date=race_date, code_sha=code_sha, source_fallback=source_fallback) for race in races for runner in (race.get("runners") or [])]


def coverage_report(rows: Iterable[Mapping[str, Any]], *, race_date: str, code_sha: str) -> dict[str, Any]:
    materialized = list(rows)
    field_counts: Counter[str] = Counter()
    for row in materialized:
        field_counts.update(key for key, present in (row.get("field_coverage") or {}).items() if present)
    total = len(materialized)
    report = {"schema_version": SCHEMA_VERSION, "race_date": race_date, "runner_count": total, "race_count": len({str(row.get("race_id") or "") for row in materialized if row.get("race_id")}), "coverage_status_counts": dict(sorted(Counter(str(row.get("coverage_status") or "UNKNOWN") for row in materialized).items())), "field_coverage": {key: {"captured": count, "total": total, "pct": round(count / total, 6) if total else None} for key, count in sorted(field_counts.items())}, "code_sha": code_sha or "unknown", "production_influence": False, "paper_sim_only": True}
    report["report_sha256"] = _sha256(report)
    return report


def write_local_artifacts(rows: Iterable[Mapping[str, Any]], *, report: Mapping[str, Any], output_dir: Path) -> tuple[Path, Path]:
    """Write diagnostic copies only; Supabase remains the durable record."""
    materialized = list(rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    date_tag = str(report["race_date"]).replace("-", "_")
    rows_path = output_dir / f"official_handicap_ledger_{date_tag}.jsonl"
    report_path = output_dir / f"official_handicap_ledger_coverage_{date_tag}.json"
    with rows_path.open("w", encoding="utf-8") as handle:
        for row in materialized:
            handle.write(json.dumps(dict(row), sort_keys=True, ensure_ascii=False) + "\n")
    report_path.write_text(json.dumps(dict(report), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return rows_path, report_path


def persist_supabase_rows(rows: Iterable[Mapping[str, Any]], *, client: Any) -> dict[str, int]:
    materialized = list(rows)
    if not materialized:
        return {"attempted": 0, "inserted": 0, "existing": 0}
    response = client.table("official_handicap_ledger").upsert(materialized, on_conflict="race_id,horse_id,input_sha256", ignore_duplicates=True).execute()
    inserted = len(getattr(response, "data", None) or [])
    return {"attempted": len(materialized), "inserted": inserted, "existing": len(materialized) - inserted}


def persist_supabase_report(report: Mapping[str, Any], *, client: Any) -> dict[str, int]:
    response = client.table("official_handicap_ledger_reports").upsert([dict(report)], on_conflict="race_date,report_sha256", ignore_duplicates=True).execute()
    inserted = len(getattr(response, "data", None) or [])
    return {"attempted": 1, "inserted": inserted, "existing": 1 - inserted}
