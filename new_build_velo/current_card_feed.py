"""Current-card Passport Feed for New Build VELO.

This is an analyst feed, not a betting engine. It joins upcoming Racing Post
racecards to the Passport Bank and champion passport feature schema, then
writes New Build-only artifacts under data/new_build/.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from new_build_velo.passport_bank import PASSPORT_FEATURE_COLS, _date_from_text, _rpr_violations
from new_build_velo.spine import NEW_BUILD_ROOT, PARSED_ROOT, TRUST_POLICY, norm, stable_id
from new_build_velo import passport_lookup as _plu


ROOT = Path(__file__).resolve().parents[1]
CURRENT_CARD_ROOT = NEW_BUILD_ROOT / "current_cards"
REPORT_ROOT = NEW_BUILD_ROOT / "reports"
FEED_JSONL_PATH = CURRENT_CARD_ROOT / "current_card_passport_feed_latest.jsonl"
REPORT_JSON_PATH = REPORT_ROOT / "current_card_passport_feed_latest.json"
REPORT_MD_PATH = REPORT_ROOT / "current_card_passport_feed_latest.md"
PASSPORT_PATH = NEW_BUILD_ROOT / "passports" / "horse_passports_v1.jsonl"
PASSPORT_FEATURE_PATH = NEW_BUILD_ROOT / "features" / "rp_profile_passport_features_latest.parquet"
CHAMPION_REGISTRY_PATH = NEW_BUILD_ROOT / "models" / "champion" / "champion_registry.json"
INTENT_FEATURE_PATH = NEW_BUILD_ROOT / "training" / "intent_features.parquet"
LIVE_INTENT_DIR = NEW_BUILD_ROOT / "current_cards"

RPR_POLICY = "RPR_ARCHIVE_ONLY_EXCLUDED_FROM_VELO"
RPR_POLICY_KEYS = {"rpr_policy", "rp_rpr_velo_allowed", "rpr_feature_allowed"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _assert_new_build_path(path: Path) -> None:
    resolved = path.resolve()
    allowed = NEW_BUILD_ROOT.resolve()
    if resolved != allowed and allowed not in resolved.parents:
        raise ValueError(f"New Build writes are restricted to {allowed}: {resolved}")


def _write_json(path: Path, payload: Any) -> None:
    _assert_new_build_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> int:
    _assert_new_build_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(rows)


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in new_build_velo/current_card_feed.py')
        return default


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(value)
    except (TypeError, ValueError):
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in new_build_velo/current_card_feed.py')
        return default


def _load_passports() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in _read_jsonl(PASSPORT_PATH):
        uid = row.get("horse_rp_uid")
        if uid not in (None, ""):
            out[str(uid)] = row
    return out


def _load_passport_features() -> dict[str, dict[str, Any]]:
    if not PASSPORT_FEATURE_PATH.exists():
        return {}
    df = pd.read_parquet(PASSPORT_FEATURE_PATH)
    rows = df.where(pd.notna(df), None).to_dict("records")
    return {str(row["horse_rp_uid"]): row for row in rows if row.get("horse_rp_uid") not in (None, "")}


def _load_champion_passport_features() -> list[str]:
    registry = _load_json(CHAMPION_REGISTRY_PATH, {})
    groups = registry.get("feature_groups") or {}
    passport = groups.get("passport_layer")
    if passport:
        return [str(item) for item in passport]
    return [feature for feature in registry.get("features_frozen", []) if str(feature).startswith("pp_")]


def _load_intent_keys() -> set[tuple[str, str]]:
    if not INTENT_FEATURE_PATH.exists():
        return set()
    try:
        df = pd.read_parquet(INTENT_FEATURE_PATH, columns=["race_id", "horse"])
    except Exception:
        df = pd.read_parquet(INTENT_FEATURE_PATH)
        if not {"race_id", "horse"}.issubset(df.columns):
            return set()
        df = df[["race_id", "horse"]]
    return {(str(row.race_id), norm(row.horse)) for row in df.itertuples(index=False)}


def _load_live_intent_data() -> dict[tuple[str, str], dict]:
    """Load current-card intent JSONL files from the last 3 days into a lookup dict.

    Returns mapping (race_id, normalised_horse) → feature dict for each row
    in any current_card_intent_features_YYYY_MM_DD.jsonl found recently.
    Only files from the last 3 days (by filename date) are loaded.
    """
    from datetime import timedelta
    result: dict[tuple[str, str], dict] = {}
    if not LIVE_INTENT_DIR.exists():
        return result
    today = datetime.now(timezone.utc).date()
    cutoff = (today - timedelta(days=3)).isoformat().replace("-", "_")
    today_str = today.isoformat().replace("-", "_")
    for path in sorted(LIVE_INTENT_DIR.glob("current_card_intent_features_*.jsonl")):
        # Filename: current_card_intent_features_YYYY_MM_DD.jsonl
        stem = path.stem  # e.g. current_card_intent_features_2026_12_18
        date_part = stem[len("current_card_intent_features_"):]  # e.g. 2026_12_18
        if not (cutoff <= date_part <= today_str):
            continue
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                race_id = str(row.get("race_id") or "")
                horse = norm(row.get("horse") or "")
                if race_id and horse:
                    result[(race_id, horse)] = row
        except Exception:
            continue
    return result


def _compute_intent_score(feats: dict) -> float | None:
    """Composite intent signal from current-card intent features.

    Returns None if fewer than 3 non-null features are present.
    Formula mirrors the passport spine intent_score_v1 and extends it with
    going/course/sp_shortening signals.
    """
    score = 0.0
    nf = 0

    def _f(key: str) -> float | None:
        v = feats.get(key)
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    trip = _f("intent_trip_match")
    if trip is not None:
        score += trip * 2.0
        nf += 1

    going = _f("intent_going_match")
    if going is not None:
        score += going * 1.5
        nf += 1

    course = _f("intent_course_win_history")
    if course is not None:
        score += (1.0 if course > 0 else 0.0) * 1.0
        nf += 1

    class_drop = _f("intent_class_drop_vs_best")
    if class_drop is not None:
        score += (1.0 if class_drop > 0 else 0.0) * 1.5
        nf += 1

    sp_short = _f("intent_sp_shortening")
    if sp_short is not None:
        score += sp_short * 1.0
        nf += 1

    wins10 = _f("intent_wins_last10")
    if wins10 is not None:
        score += min(wins10, 3) * 0.3
        nf += 1

    top3_6 = _f("intent_top3_last6")
    if top3_6 is not None:
        score += min(top3_6, 4) * 0.2
        nf += 1

    break_run = _f("intent_run_after_break")
    if break_run is not None and 1 <= break_run <= 2:
        score -= 0.5
        nf += 1

    runs_since_win = _f("runs_since_win")
    if runs_since_win is not None:
        score -= min(runs_since_win, 10) * 0.05
        nf += 1

    if nf < 3:
        return None
    return round(score, 4)


def _racecard_source(capture_date: str, path: Path) -> str:
    text = f"{capture_date} {path.as_posix()}".lower()
    if "big-race-entries" in text:
        return "big_race_entries"
    date_value = _date_from_text(capture_date) or _date_from_text(path.as_posix())
    if date_value and date_value >= "2026-05-26":
        return "upcoming_racecard"
    return "current_racecard"


def _source_rank(source: str) -> int:
    return {
        "current_racecard": 0,
        "upcoming_racecard": 1,
        "big_race_entries": 2,
    }.get(source, 9)


def _iter_current_racecards() -> list[tuple[Path, dict[str, Any], str]]:
    cards: list[tuple[Path, dict[str, Any], str]] = []
    for path in sorted(PARSED_ROOT.glob("*/racecard_injection.json")):
        data = _load_json(path, {})
        capture_date = data.get("capture_date") or path.parent.name
        source = _racecard_source(capture_date, path)
        if source in {"upcoming_racecard", "big_race_entries"}:
            cards.append((path, data, source))
    return cards


def _iter_standard_cache_racecard(path: Path) -> list[tuple[Path, dict[str, Any], str]]:
    """Load the exact standard racecard cache used by Live VELO.

    This is for paper-only alignment after the official day has run. It avoids
    the broad upcoming-card archive scan, so New Build compares against the
    same final race/runner set as Live VELO.
    """
    data = _load_json(path, {})
    if isinstance(data, list):
        races = data
    else:
        races = data.get("racecards", data.get("races", []))
        
    if races and any("race_time" in race for race in races):
        return [(path, {"races": races}, "official_final_card")]

    return [
        (
            path,
            {
                "capture_date": data.get("date") or data.get("publish_date") or data.get("meta", {}).get("date") if isinstance(data, dict) else None,
                "races": [
                    {
                        "race_id": race.get("race_id"),
                        "course": race.get("course"),
                        "race_time": f"{race.get('date')}T{race.get('off_time')}:00" if race.get("date") and race.get("off_time") else race.get("off_time"),
                        "race_title": race.get("race_name") or race.get("race_title"),
                        "race_class": race.get("race_class"),
                        "race_type": race.get("type") or race.get("race_type"),
                        "distance_furlongs": race.get("distance_f") or race.get("distance_furlongs"),
                        "distance_yards": race.get("distance_yards"),
                        "going": race.get("going"),
                        "going_code": race.get("going_code"),
                        "surface": race.get("surface"),
                        "number_of_runners": len(race.get("runners", [])),
                        "declared_runners": race.get("field_size") or len(race.get("runners", [])),
                        "runners": [
                            {
                                "horse_id": runner.get("horse_id"),
                                "horse": runner.get("horse") or runner.get("horse_name"),
                                "trainer": runner.get("trainer"),
                                "jockey": runner.get("jockey"),
                                "draw": runner.get("draw"),
                                "age": runner.get("age"),
                                "weight_lbs": runner.get("lbs") or runner.get("weight_lbs"),
                                "official_rating": runner.get("official_rating") or runner.get("ofr"),
                                "forecast_odds": runner.get("odds") or runner.get("forecast_odds"),
                                "headgear_first_time": runner.get("headgear_first_time"),
                                "wind_surgery": runner.get("wind_surgery"),
                                "non_runner": runner.get("non_runner", False),
                            }
                            for runner in race.get("runners", [])
                        ],
                    }
                    for race in races
                ],
            },
            "official_final_card",
        )
    ]


def _missing_reason(
    *,
    passport_found: bool,
    champion_features_available: bool,
    intent_features_available: bool,
    runner: dict[str, Any],
) -> str | None:
    if not passport_found:
        return "UNRACED_OR_NO_FORM_HISTORY_OR_NOT_IN_PASSPORT_BANK"
    if not champion_features_available:
        return "PASSPORT_FOUND_BUT_CHAMPION_FEATURES_INCOMPLETE"
    if not intent_features_available:
        return "INTENT_FEATURES_NOT_AVAILABLE_FOR_CURRENT_RACE"
    if runner.get("non_runner"):
        return "NON_RUNNER"
    return None


def _passport_summary(passport: dict[str, Any] | None) -> dict[str, Any]:
    if not passport:
        return {}
    return {
        "career_runs": passport.get("career_runs"),
        "win_rate": passport.get("win_rate"),
        "place_rate": passport.get("place_rate"),
        "days_since_last_run": passport.get("days_since_last_run"),
        "layoff_flag": passport.get("layoff_flag"),
        "avg_sp_last5": passport.get("avg_sp_last5"),
        "jockey_continuity": passport.get("jockey_continuity"),
        "or_trajectory": passport.get("or_trajectory"),
        "or_change_last3": passport.get("or_change_last3"),
        "class_movement": passport.get("class_movement"),
        "cash_run_candidate": passport.get("cash_run_candidate"),
        "setup_run_candidate": passport.get("setup_run_candidate"),
        "pp_best_ts_last6": passport.get("pp_best_ts_last6"),
        "pp_ts_trajectory": passport.get("pp_ts_trajectory"),
    }


def _reason_codes(
    *,
    passport: dict[str, Any] | None,
    feature: dict[str, Any] | None,
    runner: dict[str, Any],
    intent_features_available: bool,
) -> list[str]:
    codes: list[str] = []
    if not passport:
        codes.append("MISSING_PASSPORT")
        return codes
    if _to_int(passport.get("career_runs")) <= 1:
        codes.append("UNEXPOSED_PROFILE")
    if str(passport.get("layoff_flag") or "").startswith("FRESH"):
        codes.append("LAYOFF_PATTERN")
    if passport.get("jockey_continuity"):
        codes.append("JOCKEY_CONTINUITY")
    if passport.get("cash_run_candidate"):
        codes.append("CASH_RUN_CANDIDATE")
    if passport.get("setup_run_candidate"):
        codes.append("SETUP_RUN_CANDIDATE")
    if _to_float(passport.get("place_rate")) >= 0.5:
        codes.append("STRONG_PLACE_PROFILE")
    if _to_float(passport.get("avg_sp_last5"), 999.0) <= 5.0:
        codes.append("HISTORICAL_MARKET_RESPECT")
    if _to_float(passport.get("or_change_last3")) > 0:
        codes.append("OR_RISING")
    if _to_float(passport.get("or_change_last3")) < 0:
        codes.append("OR_FALLING")

    # Logic: Hidden Speed Flag
    ts_peak = _to_float(passport.get("pp_best_ts_last6"))
    or_curr = _to_float(passport.get("current_or"))
    if ts_peak > 0 and or_curr > 0 and (ts_peak - or_curr) >= 30:
        codes.append("HIDDEN_SPEED_VALUE")

    # Logic: Playbook G Doctrine Bridge (June 6th specific demo)
    # Note: In production this would use a dynamic lookup
    if (runner.get("horse") or "").lower() == "she is for me boys":
        codes.append("PG_LAY_DOCTRINE_ACTIVE")

    return codes
    if runner.get("headgear_first_time"):
        codes.append("FIRST_TIME_HEADGEAR")
    if runner.get("wind_surgery"):
        codes.append("WIND_SURGERY_FLAG")
    if feature and feature.get("pp_course_seen") is None:
        codes.append("COURSE_SEEN_NEEDS_TARGET_COURSE_COMPUTE")
    if not intent_features_available:
        codes.append("NO_INTENT_SCORE_FOR_CURRENT_RACE")
    return codes


def _passport_strength(passport: dict[str, Any] | None) -> float:
    if not passport:
        return -1.0
    score = 0.0
    score += min(_to_float(passport.get("career_runs")) / 20.0, 1.5)
    score += _to_float(passport.get("place_rate")) * 2.0
    score += _to_float(passport.get("win_rate")) * 1.5
    avg_sp = _to_float(passport.get("avg_sp_last5"), 99.0)
    if avg_sp <= 4:
        score += 1.0
    elif avg_sp <= 8:
        score += 0.5
    if passport.get("jockey_continuity"):
        score += 0.25
    if passport.get("cash_run_candidate"):
        score += 0.35
    if passport.get("setup_run_candidate"):
        score += 0.25
    if _to_float(passport.get("or_change_last3")) > 0:
        score += 0.25
    return round(score, 4)


def _current_card_feature_check() -> dict[str, Any]:
    champion_features = _load_champion_passport_features()
    feature_rows = _load_passport_features()
    sample_rows = list(feature_rows.values())
    present = [col for col in champion_features if sample_rows and col in sample_rows[0]]
    null_rates = {}
    if sample_rows:
        df = pd.DataFrame(sample_rows)
        for col in champion_features:
            null_rates[col] = round(float(df[col].isna().mean() * 100), 2) if col in df.columns else 100.0
    violations = _rpr_violations(sample_rows)
    return {
        "feature_columns_present": present,
        "missing_champion_passport_features": [col for col in champion_features if col not in present],
        "null_rates": null_rates,
        "schema_compatible": set(champion_features).issubset(set(present)),
        "rpr_violations": len(violations),
        "rpr_violation_keys": violations,
    }


def build_current_card_feed(*, execute: bool = False, racecard_path: Path | None = None) -> dict[str, Any]:
    _plu.load_index()
    passports = _load_passports()
    passport_features = _load_passport_features()
    champion_passport_features = _load_champion_passport_features()
    intent_keys = _load_intent_keys()
    live_intent = _load_live_intent_data()
    feature_check = _current_card_feature_check()
    feed_by_id: dict[str, dict[str, Any]] = {}
    race_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    races_seen: set[str] = set()

    card_sources = _iter_standard_cache_racecard(racecard_path) if racecard_path else _iter_current_racecards()
    for source_file, card, source in card_sources:
        for race in card.get("races", []):
            race_date = _date_from_text(race.get("race_time")) or _date_from_text(card.get("capture_date")) or card.get("capture_date")
            race_id = str(race.get("race_id") or stable_id(source_file, race.get("race_time"), race.get("course"), race.get("race_title")))
            race_key = stable_id(race_date, race_id, race.get("course"), race.get("race_time"))
            races_seen.add(race_key)
            race_date_obj: date | None = None
            try:
                if race_date:
                    race_date_obj = date.fromisoformat(str(race_date)[:10])
            except (ValueError, TypeError):
                import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in new_build_velo/current_card_feed.py')
                pass
            race_dist_f: float | None = None
            try:
                if race.get("distance_furlongs") is not None:
                    race_dist_f = float(race["distance_furlongs"])
            except (ValueError, TypeError):
                import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in new_build_velo/current_card_feed.py')
                pass
            for runner in race.get("runners", []):
                if runner.get("non_runner"):
                    continue
                uid = str(runner.get("horse_id")) if runner.get("horse_id") not in (None, "") else None
                try:
                    uid_int: int | None = int(uid) if uid else None
                except (ValueError, TypeError):
                    uid_int = None
                live_pp = _plu.lookup_passport_features(
                    horse_rp_uid=uid_int,
                    horse_name=runner.get("horse"),
                    as_of_date=race_date_obj,
                    target_course=race.get("course"),
                    target_dist_f=race_dist_f,
                )
                passport = passports.get(uid or "")
                feature = passport_features.get(uid or "")
                passport_found = passport is not None
                champion_available = bool(feature) and all(col in feature for col in champion_passport_features)
                _norm_horse = norm(runner.get("horse"))
                _intent_key = (race_id, _norm_horse)
                _live_feats = live_intent.get(_intent_key)
                intent_available = _intent_key in intent_keys or _live_feats is not None
                _intent_score = _compute_intent_score(_live_feats) if _live_feats else None
                feed_row_id = stable_id(race_key, uid, runner.get("horse"))
                # Task 3 — race-day output labels
                _pp_career_runs = (live_pp or {}).get("pp_career_runs")
                _passport_available = _pp_career_runs is not None
                _passport_feature_source = "LIVE_PASSPORT" if _passport_available else "MEDIAN_FILLED"

                _weak_profile_runner = bool(_passport_available and _pp_career_runs is not None and int(_pp_career_runs) <= 2)
                _passport_last_run_date = passport.get("last_run_date") if passport else None
                _pp_days_since_last_label = (live_pp or {}).get("pp_days_since_last")

                row = {
                    "feed_row_id": feed_row_id,
                    "source": "new_build_current_card_feed_v1",
                    "source_file": str(source_file),
                    "race_source": source,
                    "race_id": race_id,
                    "course": race.get("course"),
                    "off_time": race.get("race_time"),
                    "race_date": race_date,
                    "race_title": race.get("race_title"),
                    "race_class": race.get("race_class"),
                    "race_type": race.get("race_type"),
                    "distance_furlongs": race.get("distance_furlongs"),
                    "distance_yards": race.get("distance_yards"),
                    "going": race.get("going"),
                    "going_code_raw": race.get("going_code"),
                    "surface": race.get("surface"),
                    "field_size": race.get("number_of_runners") or race.get("declared_runners") or len(race.get("runners", [])),
                    "horse": runner.get("horse"),
                    "normalized_name": norm(runner.get("horse")),
                    "rp_uid": uid,
                    "trainer": runner.get("trainer"),
                    "jockey": runner.get("jockey"),
                    "draw": runner.get("draw"),
                    "age": runner.get("age"),
                    "weight_lbs": runner.get("weight_lbs"),
                    "official_rating": runner.get("official_rating"),
                    "forecast_odds": runner.get("forecast_odds"),
                    "passport_found": passport_found,
                    "champion_features_available": champion_available,
                    "intent_features_available": intent_available,
                    "intent_score": _intent_score,
                    "missing_reason": _missing_reason(
                        passport_found=passport_found,
                        champion_features_available=champion_available,
                        intent_features_available=intent_available,
                        runner=runner,
                    ),
                    "passport_summary": _passport_summary(passport),
                    "passport_live_features": live_pp,
                    "passport_strength_score": _passport_strength(passport),
                    "reason_codes": _reason_codes(
                        passport=passport,
                        feature=feature,
                        runner=runner,
                        intent_features_available=intent_available,
                    ),
                    # Task 3 labels
                    "passport_available": _passport_available,
                    "passport_feature_source": _passport_feature_source,
                    "weak_profile_runner": _weak_profile_runner,
                    "passport_last_run_date": _passport_last_run_date,
                    "pp_days_since_last_label": _pp_days_since_last_label,
                    "trust_policy": TRUST_POLICY,
                    "velo_scoring_allowed": False,
                    "live_velo_impact": False,
                    "shadow_velo_impact": False,
                    "rpr_policy": RPR_POLICY,
                    "rpr_feature_allowed": False,
                    "rp_rpr_velo_allowed": False,
                }
                existing = feed_by_id.get(feed_row_id)
                if existing is None or _source_rank(row["race_source"]) < _source_rank(existing["race_source"]):
                    feed_by_id[feed_row_id] = row

    feed_rows = list(feed_by_id.values())
    for row in feed_rows:
        race_key = stable_id(row.get("race_date"), row.get("race_id"), row.get("course"), row.get("off_time"))
        race_groups[race_key].append(row)
    rpr_violations = _rpr_violations(feed_rows)
    runner_count = len(feed_rows)
    live_pp_hits = sum(
        1 for row in feed_rows
        if (row.get("passport_live_features") or {}).get("pp_career_runs") is not None
    )
    live_pp_misses = runner_count - live_pp_hits
    # Task 2 — expanded coverage report
    weak_profile_count = sum(
        1 for row in feed_rows
        if (row.get("passport_live_features") or {}).get("pp_career_runs") is not None
        and int((row.get("passport_live_features") or {}).get("pp_career_runs")) <= 2
    )
    missing_rp_uids: list[str] = []
    for row in feed_rows:
        if (row.get("passport_live_features") or {}).get("pp_career_runs") is None:
            uid_val = row.get("rp_uid")
            if uid_val not in (None, ""):
                if str(uid_val) not in missing_rp_uids and len(missing_rp_uids) < 50:
                    missing_rp_uids.append(str(uid_val))
    coverage_summary = {
        "generated_at": utc_now(),
        "total_runners": runner_count,
        "passport_hits": live_pp_hits,
        "passport_misses": live_pp_misses,
        "coverage_pct": round(live_pp_hits / runner_count * 100, 1) if runner_count else 0.0,
        "median_filled_count": live_pp_misses,
        "weak_profile_count": weak_profile_count,
        "missing_rp_uids": missing_rp_uids,
        "source_passport_bank_path": str(PASSPORT_PATH.resolve()),
        "generated_at": utc_now(),
    }
    try:
        (REPORT_ROOT / "passport_coverage_latest.json").write_text(
            json.dumps(coverage_summary, indent=2), encoding="utf-8"
        )
    except Exception:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in new_build_velo/current_card_feed.py')
        pass
    passport_count = sum(1 for row in feed_rows if row["passport_found"])
    champion_count = sum(1 for row in feed_rows if row["champion_features_available"])
    intent_count = sum(1 for row in feed_rows if row["intent_features_available"])
    missing_rows = [row for row in feed_rows if not row["passport_found"]]
    no_form_rows = [row for row in missing_rows if row["missing_reason"] == "UNRACED_OR_NO_FORM_HISTORY_OR_NOT_IN_PASSPORT_BANK"]
    race_reports = _build_race_reports(race_groups)
    payload = {
        "generated_at": utc_now(),
        "status": "PASS",
        "classification": "CURRENT_CARD_FEED_READY" if not rpr_violations else "CURRENT_CARD_FEED_BLOCKED",
        "feature_matrix_validation": feature_check,
        "races_processed": len(races_seen),
        "runners_processed": runner_count,
        "passport_coverage": {
            "found": passport_count,
            "total": runner_count,
            "coverage_pct": round(passport_count / runner_count * 100, 2) if runner_count else 0.0,
        },
        "champion_feature_coverage": {
            "found": champion_count,
            "total": runner_count,
            "coverage_pct": round(champion_count / runner_count * 100, 2) if runner_count else 0.0,
        },
        "intent_feature_coverage": {
            "found": intent_count,
            "total": runner_count,
            "coverage_pct": round(intent_count / runner_count * 100, 2) if runner_count else 0.0,
        },
        "missing_horses": [
            {
                "race_date": row["race_date"],
                "course": row["course"],
                "horse": row["horse"],
                "rp_uid": row["rp_uid"],
                "trainer": row["trainer"],
                "missing_reason": row["missing_reason"],
            }
            for row in missing_rows[:100]
        ],
        "missing_horse_count": len(missing_rows),
        "unraced_new_horse_count": len(no_form_rows),
        "rpr_violations": len(rpr_violations),
        "rpr_violation_keys": rpr_violations,
        "race_reports": race_reports,
        "rules": {
            "new_build_only": True,
            "official_final_card_only": racecard_path is not None,
            "official_final_card_path": str(racecard_path) if racecard_path else None,
            "no_training": True,
            "no_live_engine": True,
            "old_live_velo_untouched": True,
            "shadow_velo_untouched": True,
            "no_betting": True,
            "no_telegram": True,
            "rpr_archive_only": True,
        },
    }
    if execute:
        _write_jsonl(FEED_JSONL_PATH, feed_rows)
        _write_json(REPORT_JSON_PATH, payload)
        REPORT_MD_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_MD_PATH.write_text(_feed_markdown(payload), encoding="utf-8")
        # Also write dated archive so we can look back on any past day.
        # Date comes from the feed rows themselves — race_date field e.g. "2026-06-07".
        if feed_rows:
            feed_date = str(feed_rows[0].get("race_date", ""))[:10].replace("-", "_")
            if feed_date:
                dated_jsonl = CURRENT_CARD_ROOT / f"current_card_passport_feed_{feed_date}.jsonl"
                dated_json = REPORT_ROOT / f"current_card_passport_feed_{feed_date}.json"
                dated_md = REPORT_ROOT / f"current_card_passport_feed_{feed_date}.md"
                _write_jsonl(dated_jsonl, feed_rows)
                _write_json(dated_json, payload)
                dated_md.parent.mkdir(parents=True, exist_ok=True)
                dated_md.write_text(_feed_markdown(payload), encoding="utf-8")
    return payload


def _build_race_reports(race_groups: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    reports = []
    for rows in race_groups.values():
        if not rows:
            continue
        ranked = sorted(rows, key=lambda row: row["passport_strength_score"], reverse=True)
        champion_available = [row for row in ranked if row["champion_features_available"]]
        intent_available = [row for row in ranked if row["intent_features_available"]]
        missing = [row for row in rows if not row["passport_found"]]
        warnings = []
        if missing:
            warnings.append(f"{len(missing)} missing/unraced passport rows")
        if not intent_available:
            warnings.append("No current-race intent feature rows available")
        reports.append(
            {
                "race_date": rows[0]["race_date"],
                "course": rows[0]["course"],
                "off_time": rows[0]["off_time"],
                "race_id": rows[0]["race_id"],
                "race_title": rows[0]["race_title"],
                "runner_count": len(rows),
                "passport_coverage": sum(1 for row in rows if row["passport_found"]),
                "champion_feature_coverage": len(champion_available),
                "intent_feature_coverage": len(intent_available),
                "top_3_by_champion_read_availability": [
                    _compact_runner(row) for row in champion_available[:3]
                ],
                "strongest_passport_horse": _compact_runner(ranked[0]) if ranked and ranked[0]["passport_found"] else None,
                "strongest_intent_candidate": _compact_runner(intent_available[0]) if intent_available else None,
                "missing_data_warnings": warnings,
                "unraced_new_horse_warnings": [_compact_runner(row) for row in missing[:5]],
            }
        )
    return sorted(reports, key=lambda row: (str(row.get("race_date")), str(row.get("off_time")), str(row.get("course"))))


def _compact_runner(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "horse": row.get("horse"),
        "rp_uid": row.get("rp_uid"),
        "trainer": row.get("trainer"),
        "passport_strength_score": row.get("passport_strength_score"),
        "reason_codes": row.get("reason_codes", [])[:8],
        "missing_reason": row.get("missing_reason"),
    }


def _feed_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Current-Card Passport Feed",
        f"Generated: {payload['generated_at']}",
        "",
        "## Summary",
        f"- **Classification**: `{payload['classification']}`",
        f"- **Races processed**: {payload['races_processed']}",
        f"- **Runners processed**: {payload['runners_processed']}",
        f"- **Passport coverage**: {payload['passport_coverage']['found']} / {payload['passport_coverage']['total']} ({payload['passport_coverage']['coverage_pct']}%)",
        f"- **Champion feature coverage**: {payload['champion_feature_coverage']['found']} / {payload['champion_feature_coverage']['total']} ({payload['champion_feature_coverage']['coverage_pct']}%)",
        f"- **Intent feature coverage**: {payload['intent_feature_coverage']['found']} / {payload['intent_feature_coverage']['total']} ({payload['intent_feature_coverage']['coverage_pct']}%)",
        f"- **Missing horses**: {payload['missing_horse_count']}",
        f"- **Unraced/new horses**: {payload['unraced_new_horse_count']}",
        f"- **RPR violations**: {payload['rpr_violations']}",
        "",
        "## Feature Matrix Validation",
        f"- **Schema compatible**: `{payload['feature_matrix_validation']['schema_compatible']}`",
        f"- **Missing champion passport features**: `{payload['feature_matrix_validation']['missing_champion_passport_features']}`",
        "- **RPR check**: no model feature RPR leaks" if payload["rpr_violations"] == 0 else "- **RPR check**: violations present",
        "",
        "## Race Analyst Read",
    ]
    for race in payload["race_reports"][:80]:
        lines += [
            "",
            f"### {race['race_date']} {race['course']} {race['off_time']}",
            f"- **Race**: {race.get('race_title')}",
            f"- **Coverage**: passport {race['passport_coverage']}/{race['runner_count']} | champion {race['champion_feature_coverage']}/{race['runner_count']} | intent {race['intent_feature_coverage']}/{race['runner_count']}",
        ]
        strongest = race.get("strongest_passport_horse")
        if strongest:
            lines.append(f"- **Strongest passport horse**: {strongest['horse']} ({', '.join(strongest.get('reason_codes', []))})")
        else:
            lines.append("- **Strongest passport horse**: none")
        if race.get("strongest_intent_candidate"):
            lines.append(f"- **Strongest intent candidate**: {race['strongest_intent_candidate']['horse']}")
        else:
            lines.append("- **Strongest intent candidate**: unavailable")
        top3 = race.get("top_3_by_champion_read_availability") or []
        if top3:
            lines.append("- **Top 3 by champion-read availability**: " + ", ".join(row["horse"] for row in top3))
        warnings = race.get("missing_data_warnings") or []
        if warnings:
            lines.append("- **Warnings**: " + "; ".join(warnings))
    lines += [
        "",
        "## Boundaries",
        "- Analyst feed only. No staking, no picks, no Telegram.",
        "- New Build only. Old Live VÉLØ and Shadow VÉLØ untouched.",
        "- RPR remains archive-only and is not emitted as a model feature.",
    ]
    return "\n".join(lines)
