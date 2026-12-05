"""
build_rpdc_profiles.py
-----------------------
Derives all 5 RPDC tables from racing_horse_runs and racing_today_runners.

Run order:
  1. ingest_racing_profiles.py   — populates racing_horse_runs
  2. build_rpdc_profiles.py      — derives mark/campaign profiles + today tags

Usage:
  python scripts/build_rpdc_profiles.py             # full rebuild
  python scripts/build_rpdc_profiles.py --today     # today tags only (profiles already built)
"""

import os as _os
if not _os.environ.get('VELORIUM_ALLOW_SNAPSHOTS'):
    raise ImportError(
        f"Snapshot/archive file '{__file__}' was imported into a live Python process. "
        "This is a version-divergence hazard. If you need this file, copy it to scripts/ops/ first."
    )

import argparse
import json
import logging
import os
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger(__name__)

LEGACY_SCRIPT_STATUS = "QUARANTINED_WAVE_1_CANDIDATE_REWRITE"
LEGACY_SCRIPT_OWNER = "TBD"
LEGACY_EXECUTION_ENV = "VELO_LEGACY_ALLOW_BUILD_RPDC_PROFILES"
SB_URL = os.getenv("SUPABASE_URL", "")
SB_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY") or ""


def _require_legacy_override() -> None:
    if os.getenv(LEGACY_EXECUTION_ENV) == "1":
        return
    raise SystemExit(
        "Legacy script is quarantined and blocked by default. "
        f"Set {LEGACY_EXECUTION_ENV}=1 for an intentional run."
    )

_sb_headers_read = {
    "apikey": SB_KEY,
    "Authorization": f"Bearer {SB_KEY}",
    "Accept": "application/json",
}
_sb_headers_write = {
    **_sb_headers_read,
    "Content-Type": "application/json",
    "Prefer": "resolution=merge-duplicates,return=minimal",
}


def _sb_get(path: str) -> list[dict]:
    url = f"{SB_URL}/rest/v1/{path}"
    req = Request(url, headers=_sb_headers_read)
    try:
        with urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        log.error("Supabase GET failed: %s — %s", path, e)
        return []


def _sb_get_all(table: str, select: str, filters: str = "") -> list[dict]:
    """Paginate through all rows from a Supabase table."""
    rows = []
    limit = 1000
    offset = 0
    while True:
        path = f"{table}?select={select}&limit={limit}&offset={offset}"
        if filters:
            path += f"&{filters}"
        batch = _sb_get(path)
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < limit:
            break
        offset += limit
    return rows


def _sb_upsert(table: str, rows: list[dict], batch_size: int = 500,
               on_conflict: str = "") -> int:
    """
    Upsert rows into a Supabase table.
    on_conflict: comma-separated column names for the conflict target when the table
    has a BIGSERIAL PK but the real uniqueness is on a different column set.
    Example: on_conflict="trainer_id,owner_id"
    """
    if not rows:
        return 0
    written = 0
    url = f"{SB_URL}/rest/v1/{table}"
    if on_conflict:
        url = f"{url}?on_conflict={on_conflict}"
    for i in range(0, len(rows), batch_size):
        chunk = rows[i:i + batch_size]
        payload = json.dumps(chunk).encode()
        req = Request(url, data=payload, headers=_sb_headers_write, method="POST")
        try:
            with urlopen(req, timeout=30) as r:
                if r.status in (200, 201):
                    written += len(chunk)
        except HTTPError as e:
            log.error("Upsert failed on %s: %s — %s", table, e.code, e.read().decode()[:200])
        except URLError as e:
            log.error("Upsert network error: %s", e.reason)
    return written


def _sb_delete(table: str, filter_expr: str):
    url = f"{SB_URL}/rest/v1/{table}?{filter_expr}"
    req = Request(url, headers=_sb_headers_write, method="DELETE")
    try:
        with urlopen(req, timeout=30):
            pass
    except Exception as e:
        log.warning("Delete on %s failed: %s", table, e)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _safe_int(val):
    if val is None: return None
    try: return int(val)
    except: return None


def _pct(wins: int, runs: int) -> float | None:
    if not runs: return None
    return round(wins / runs * 100, 1)


def _distance_band(dist_f) -> str:
    if dist_f is None: return "unknown"
    f = float(dist_f)
    if f <= 6: return "sprint"
    if f <= 8: return "7-8f"
    if f <= 10: return "9-10f"
    if f <= 12: return "11-12f"
    if f <= 16: return "13-16f"
    return "2m+"


def _going_code(going: str) -> str:
    g = (going or "").lower()
    if "firm" in g: return "firm"
    if "good to firm" in g: return "good_to_firm"
    if "good" in g: return "good"
    if "good to soft" in g: return "good_to_soft"
    if "soft" in g: return "soft"
    if "heavy" in g: return "heavy"
    if "standard" in g: return "standard"
    return "unknown"


def _rest_bucket(days: int) -> str:
    if days is None: return "unknown"
    if days <= 7: return "0-7d"
    if days <= 21: return "8-21d"
    if days <= 45: return "22-45d"
    if days <= 90: return "46-90d"
    return "90d+"


# ── A. horse_mark_profile ──────────────────────────────────────────────────────

def build_horse_mark_profiles() -> int:
    log.info("Building horse_mark_profile...")
    runs = _sb_get_all(
        "racing_horse_runs",
        "horse_id,horse,run_date,official_rating,position,course,distance_f,going,trainer_id,trainer",
        "order=horse_id.asc,run_date.asc"
    )
    log.info("  Loaded %d run rows", len(runs))

    # Group by horse
    by_horse: dict[str, list[dict]] = defaultdict(list)
    for r in runs:
        by_horse[r["horse_id"]].append(r)

    today = date.today()
    profiles = []

    for horse_id, horse_runs in by_horse.items():
        # Sort chronologically
        horse_runs.sort(key=lambda x: x.get("run_date") or "")

        last_run = horse_runs[-1]
        horse_name = last_run.get("horse", "")
        trainer_id = last_run.get("trainer_id")
        trainer = last_run.get("trainer", "")

        # Current OR = most recent non-null OR
        current_or = None
        for r in reversed(horse_runs):
            if r.get("official_rating") is not None:
                current_or = _safe_int(r["official_rating"])
                break

        # Last winning OR
        last_winning_or = None
        last_win_date = None
        for r in reversed(horse_runs):
            if str(r.get("position", "")).strip() == "1":
                if r.get("official_rating") is not None:
                    last_winning_or = _safe_int(r["official_rating"])
                    last_win_date = r.get("run_date")
                    break

        # Best placing OR
        best_place_or = None
        last_place_date = None
        for r in reversed(horse_runs):
            pos = str(r.get("position", "")).strip()
            if pos in ("1", "2", "3"):
                if r.get("official_rating") is not None:
                    best_place_or = _safe_int(r["official_rating"])
                    last_place_date = r.get("run_date")
                    break

        # Runs since win / place
        runs_since_win = 0
        runs_since_place = 0
        found_win = False
        found_place = False
        for r in reversed(horse_runs):
            pos = str(r.get("position", "")).strip()
            if not found_win:
                if pos == "1":
                    found_win = True
                else:
                    runs_since_win += 1
            if not found_place:
                if pos in ("1", "2", "3"):
                    found_place = True
                else:
                    runs_since_place += 1

        # Campaign run number (runs since last 30d+ gap)
        campaign_run_no = 1
        for i in range(len(horse_runs) - 1, 0, -1):
            curr_date = horse_runs[i].get("run_date") or ""
            prev_date = horse_runs[i-1].get("run_date") or ""
            if curr_date and prev_date:
                try:
                    gap = (date.fromisoformat(curr_date) - date.fromisoformat(prev_date)).days
                    if gap >= 30:
                        break
                    campaign_run_no += 1
                except:
                    break

        # Days since last run
        last_run_date = last_run.get("run_date")
        days_since_run = None
        if last_run_date:
            try:
                days_since_run = (today - date.fromisoformat(last_run_date)).days
            except:
                pass

        # Best course (most wins, then most runs)
        course_wins: dict[str, int] = defaultdict(int)
        course_runs_ct: dict[str, int] = defaultdict(int)
        for r in horse_runs:
            c = r.get("course", "")
            if c:
                course_runs_ct[c] += 1
                if str(r.get("position", "")).strip() == "1":
                    course_wins[c] += 1
        best_course = max(course_wins, key=course_wins.get) if course_wins else (
            max(course_runs_ct, key=course_runs_ct.get) if course_runs_ct else None
        )

        # Best distance band
        dist_wins: dict[str, int] = defaultdict(int)
        for r in horse_runs:
            if str(r.get("position", "")).strip() == "1":
                dist_wins[_distance_band(r.get("distance_f"))] += 1
        best_dist = max(dist_wins, key=dist_wins.get) if dist_wins else None

        # Preferred going
        going_wins: dict[str, int] = defaultdict(int)
        for r in horse_runs:
            if str(r.get("position", "")).strip() == "1":
                going_wins[_going_code(r.get("going", ""))] += 1
        pref_going = max(going_wins, key=going_wins.get) if going_wins else None

        # OR delta
        or_delta_win = (current_or - last_winning_or) if (current_or and last_winning_or) else None
        or_delta_place = (current_or - best_place_or) if (current_or and best_place_or) else None

        # Handicap relief: OR dropped in last 3 runs
        relief_active = False
        if len(horse_runs) >= 3:
            recent_ors = [_safe_int(r.get("official_rating")) for r in horse_runs[-3:]]
            valid = [x for x in recent_ors if x is not None]
            if len(valid) >= 2 and valid[0] > valid[-1]:
                relief_active = True

        # Flags
        mark_ready = (or_delta_win is not None and or_delta_win <= 0)
        mark_near = (or_delta_win is not None and 0 < or_delta_win <= 3)
        below_mark = (or_delta_win is not None and or_delta_win < 0)
        place_ready = (or_delta_place is not None and or_delta_place <= 0)

        profiles.append({
            "horse_id": horse_id,
            "horse": horse_name,
            "trainer_id": trainer_id,
            "trainer": trainer,
            "current_or": current_or,
            "last_winning_or": last_winning_or,
            "best_place_or": best_place_or,
            "or_delta_to_win": or_delta_win,
            "or_delta_to_place": or_delta_place,
            "runs_since_win": runs_since_win,
            "runs_since_place": runs_since_place,
            "campaign_run_no": campaign_run_no,
            "days_since_run": days_since_run,
            "last_run_date": last_run_date,
            "last_win_date": last_win_date,
            "last_place_date": last_place_date,
            "best_course": best_course,
            "best_distance_band": best_dist,
            "preferred_going_code": pref_going,
            "mark_ready_flag": mark_ready,
            "mark_near_flag": mark_near,
            "below_last_win_mark_flag": below_mark,
            "place_mark_ready_flag": place_ready,
            "handicap_relief_active_flag": relief_active,
            "updated_at": datetime.now().isoformat(),
        })

    written = _sb_upsert("horse_mark_profile", profiles)
    log.info("horse_mark_profile: %d upserted", written)
    return written


# ── B. trainer_campaign_profile ────────────────────────────────────────────────

def build_trainer_campaign_p