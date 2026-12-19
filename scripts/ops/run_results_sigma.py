"""
VELO Results Reconciliation + Sigma Loop
==========================================
Results workflow: WAIT -> FETCH RESULTS -> RECONCILE -> SIGMA -> LEARN

Chain:
  velo_verdicts (today's predictions)
  + Racing API results (actual finishers)
  -> reconcile top_pick vs actual winner
  -> sigma: strike rate, frame rate, miss classes, prob calibration
  -> persist to Supabase (runner_results, learned_patterns)
  -> Telegram sigma report

Usage:
    python scripts/run_results_sigma.py [--date YYYY-MM-DD]
"""

import argparse
import base64
import hashlib
import json
import os
import sys
import urllib.request
import urllib.error
import uuid
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))

# The Nov 9 run crashed with "'charmap' codec can't encode character '→'"
# from a stray arrow in a print() statement — the container's stdout encoding
# isn't guaranteed to be UTF-8. Force it so no later print() of a non-ASCII
# character (there are many in this script's logging) can kill the run.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _norm_course(value: str) -> str:
    """Canonical normalized course name."""
    import re as _re
    v = str(value or "").strip().lower()
    v = v.replace("(aw)", "").replace("aw", "").strip()
    return _re.sub(r"[^a-z]", "", v)

from app.core.runtime_env import load_optional_env_file, utc_now_iso  # noqa: E402

load_optional_env_file(ROOT / ".env")

from src.constants import (  # noqa: E402
    validate_outcome,
    validate_tier,
)
from src.velo.verdict_loader import load_verdicts  # noqa: E402
from src.velo.learning.preoff_truth import preoff_block  # noqa: E402
from src.velo.learning.result_source_selector import runner_outcome_status  # noqa: E402


def _absent_sigma_subject(result: dict, horse_id: str, horse_name: str | None) -> str:
    """A winner proves the race ran, not that this particular horse started."""
    name = _norm_course(horse_name or "")
    for entry in result.get("non_runners") or []:
        if isinstance(entry, dict):
            entry_id = str(entry.get("horse_id") or "")
            if horse_id and entry_id:
                if entry_id == horse_id:
                    return "NON_RUNNER"
                continue
            entry = entry.get("horse") or entry.get("name") or ""
        if name and isinstance(entry, str) and _norm_course(entry) == name:
            return "NON_RUNNER"
    return "SUBJECT_UNRESOLVED"

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
NO_NOTIFY = False  # set from --no-notify in main(); suppresses all tg() sends
TODAY = date.today().strftime("%Y-%m-%d")
TODAY_DISPLAY = date.today().strftime("%d %b %Y")

RACING_USER = os.getenv("RACING_API_USERNAME", "")
RACING_PASS = os.getenv("RACING_API_PASSWORD", "")
RACING_BASE = "https://api.theracingapi.com/v1"
# User-Agent required — Cloudflare blocks without it
RACING_HEADERS = {
    "Authorization": "Basic " + base64.b64encode(f"{RACING_USER}:{RACING_PASS}".encode()).decode(),
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
}

SB_URL = os.getenv("SUPABASE_URL", "")
SB_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY", "")
SB_HEADERS = {
    "apikey": SB_KEY,
    "Authorization": f"Bearer {SB_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=minimal",
}

EXCLUDED_SIGMA_COURSES = {"saratoga"}

COURSE_ALIASES = {
    "ain": "aintree",
    "clo": "clonmel",
    "ham": "hamilton",
    "nby": "newbury",
    "rip": "ripon",
    "thi": "thirsk",
    "yor": "york",
    "chs": "chester",
    "ncs": "newcastle",
    "klb": "kilbeggan",
    "nmk": "newmarketjuly",
    # Short venue codes used in verdict race_ids → full RP course names
    "crt": "cartmel",
    "cur": "curragh",
    "trm": "tramore",
    "utt": "uttoxeter",
    "wol": "wolverhampton",
    "woa": "wolverhampton",
    "che": "cheltenham",
    "asc": "ascot",
    "eps": "epsom",
    "goo": "goodwood",
    "hyd": "haydock",
    "leo": "leopardstown",
    "nav": "navan",
    "tip": "tipperary",
    "gal": "galway",
    "kil": "killarney",
    "cor": "cork",
    "kem": "kempton",
    "lin": "lingfield",
    "san": "sandown",
    "win": "windsor",
    "not": "nottingham",
    "lei": "leicester",
    "wor": "worcester",
    "sal": "salisbury",
    "bri": "brighton",
    "cat": "catterick",
    "chp": "chepstow",
    "fai": "fairyhouse",
    "yar": "yarmouth",
    "car": "carlisle",
    "cht": "chepstow",
    "dev": "devon",
    "don": "doncaster",
    "exe": "exeter",
    "ffo": "ffos las",
    "fon": "fontwell",
    "hei": "hereford",
    "hun": "huntingdon",
    "mkt": "market rasen",
    "mus": "musselburgh",
    "nca": "newcastle",
    "ncl": "newcastle",
    "nwc": "newcastle",
    "nth": "northampton",
    "per": "perth",
    "plt": "plumpton",
    "pon": "pontefract",
    "red": "redcar",
    "sed": "sedgefield",
    "sou": "southwell",
    "str": "stratford",
    "tnt": "taunton",
    "tow": "towcester",
    "weth": "wetherby",
    "wet": "wetherby",
    "hpk": "haydock",
    "mss": "musselburgh",
    "kmp": "kempton",
}


def _canonical_course(value: str) -> str:
    course = _norm_course(value)
    return COURSE_ALIASES.get(course, course)


def _canonical_off_time(value: str) -> str:
    """Normalize 12h/24h race times to the same H.MM identity key."""
    try:
        hour, minute = map(int, str(value or "").strip().replace(":", ".").split(".")[:2])
        if hour > 12:
            hour -= 12
        return f"{hour}.{minute:02d}"
    except Exception:
        return str(value or "").strip()


def _duplicate_alias_race_ids(local_backup: dict) -> set[str]:
    """Find synthetic race IDs shadowed by an exact numeric RP course/time race."""
    canonical_keys = {
        (_canonical_course(row.get("course", "")), _canonical_off_time(row.get("off_time", "")))
        for race_id, row in local_backup.items()
        if str(race_id).isdigit()
    }
    return {
        str(race_id)
        for race_id, row in local_backup.items()
        if not str(race_id).isdigit()
        and (
            _canonical_course(row.get("course", "")),
            _canonical_off_time(row.get("off_time", "")),
        )
        in canonical_keys
    }


def _candidate_bst_times(off_time: str) -> list[str]:
    """Generate ±3-minute candidate BST time strings (HH.MM) for course-time fallback matching."""
    try:
        h, m = map(int, off_time.replace(":", ".").split("."))
        if h < 11:
            h += 12
        total = h * 60 + m
        cands = []
        for delta in range(-3, 4):
            t = total + delta
            cands.append(f"{t // 60:02d}.{t % 60:02d}")
        return cands
    except Exception:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_results_sigma.py')
        return [off_time]

SIGMA_SERVICE = "velo-results-sigma"
SIGMA_RUN_TYPE = "results_reconciliation_light"


def _pipeline_request(method: str, path: str, data: dict | None = None) -> tuple[int, bytes]:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(
        f"{SB_URL}/rest/v1{path}",
        data=body,
        method=method,
        headers={**SB_HEADERS, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""
    except Exception as exc:  # pragma: no cover
        return 0, str(exc).encode()


def _sigma_commit_sha() -> str | None:
    """The code that settled the night. Never fatal: an unknown SHA is recorded as NULL, not guessed."""
    try:
        from scripts.ops.runtime_truth_support import get_commit_sha

        sha = (get_commit_sha() or "").strip()
    except Exception:  # noqa: BLE001 - provenance must not stop a settlement
        return None
    return sha if sha and sha != "unknown" else None


def _open_sigma_run(source_date: str) -> str | None:
    existing_run_id = (os.getenv("PIPELINE_RUN_ID") or "").strip()
    if existing_run_id:
        return existing_run_id
    if not SB_URL or not SB_KEY:
        return None
    run_id = str(uuid.uuid4())
    status, body = _pipeline_request(
        "POST",
        "/pipeline_runs",
        {
            "id": run_id,
            "service_name": SIGMA_SERVICE,
            "run_type": SIGMA_RUN_TYPE,
            "source_date": source_date,
            "run_state": "running",
            # The canonical pipeline_runs contract is terminal-only: active
            # rows must have a NULL status, and completed rows carry the
            # PASS/DEGRADED/FAIL terminal status.
            "status": None,
            "trigger_source": os.getenv("TRIGGER_SOURCE", "manual") or "manual",
            "started_at": utc_now_iso(),
            "environment": os.getenv("RAILWAY_ENVIRONMENT", "production"),
            "commit_sha": _sigma_commit_sha(),
        },
    )
    if status not in (200, 201):
        detail = body.decode("utf-8", errors="replace")[:1000]
        raise RuntimeError(
            f"pipeline_runs open failed for {source_date}: HTTP {status}: {detail}"
        )
    return run_id


_SIGMA_RUN_CLOSED = False


def _sigma_persistence_complete(
    races_processed: int | None,
    results_processed: int | None,
    expected_rows: int | None = None,
) -> bool:
    """A light Sigma run is complete only when every race that requires an audit row has one.

    ``expected_rows`` overrides the default (one row per matched race) for rows that are
    legitimately excluded by design — e.g. tier-X abstentions, which have no selection to
    audit. Until 2026-12-09 the gate assumed one row per matched race, so any card that
    contained a tier-X race guaranteed a false SIGMA_AUDIT_PERSISTENCE_INCOMPLETE failure
    (seen 2026-12-05, 2026-12-06, 2026-12-08).
    """
    if expected_rows is not None:
        return (
            races_processed is not None
            and results_processed is not None
            and races_processed > 0
            and results_processed == expected_rows
        )
    return (
        races_processed is not None
        and results_processed is not None
        and races_processed > 0
        and results_processed == races_processed
    )


def _close_sigma_run(
    run_id: str | None,
    *,
    status: str,
    error: str | None = None,
    races_processed: int | None = None,
    results_processed: int | None = None,
    expected_rows: int | None = None,
) -> None:
    """Close the durable run row.

    ``races_processed`` is the number of scored races matched to an official result and
    ``results_processed`` the number of sigma_audits rows written. Until 2026-11-15 neither was
    written, so every night read "PASS, 0 races, 0 results" whether it settled 36 races or none,
    and a PASS could not be told from an empty run.
    """
    global _SIGMA_RUN_CLOSED
    if status == "PASS" and not _sigma_persistence_complete(
        races_processed, results_processed, expected_rows
    ):
        status = "FAIL"
        error = "SIGMA_AUDIT_PERSISTENCE_INCOMPLETE"
    if not run_id or not SB_URL or not SB_KEY:
        return
    if _SIGMA_RUN_CLOSED:
        # A specific reason was already recorded (e.g. SIGMA_RESULTS_INCOMPLETE_BLOCKED just
        # before its sys.exit); the __main__ SystemExit handler's generic retry must never
        # patch over it with "script exited before successful completion".
        return
    patch = {
        "run_state": "completed",
        "status": status,
        "finished_at": utc_now_iso(),
    }
    if error:
        patch["error_message"] = error[:500]
    if races_processed is not None:
        patch["races_processed"] = int(races_processed)
    if results_processed is not None:
        patch["results_processed"] = int(results_processed)
    _pipeline_request("PATCH", f"/pipeline_runs?id=eq.{run_id}", patch)
    _SIGMA_RUN_CLOSED = True


# ── helpers ──────────────────────────────────────────────────────────────────


def tg(text: str) -> bool:
    if NO_NOTIFY:
        print(f"[TG SUPPRESSED --no-notify]: {text[:60]}")
        return False
    if not TOKEN or not CHAT_ID:
        print(f"[TG SKIP]: {text[:60]}")
        return False
    try:
        body = json.dumps({"chat_id": CHAT_ID, "text": text[:4096]}).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=body, headers={"Content-Type": "application/json"}
        )
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as e:
        print(f"[TG FAIL]: {e}")
        return False


def racing_get(path: str) -> dict:
    req = urllib.request.Request(f"{RACING_BASE}{path}", headers=RACING_HEADERS)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def sb_get(path: str) -> list:
    req = urllib.request.Request(
        f"{SB_URL}/rest/v1{path}",
        headers={**SB_HEADERS, "Prefer": ""},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def sb_post(path: str, data: dict | list) -> bool:
    body = json.dumps(data).encode()
    req = urllib.request.Request(
        f"{SB_URL}/rest/v1{path}",
        data=body,
        headers=SB_HEADERS,
    )
    try:
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as e:
        print(f"  [SB POST FAIL] {path}: {e}")
        return False


def _off_to_timestamp(race_date: str, off: str) -> str:
    """Convert VELO off time '2.30' (H.MM) to ISO timestamp '2026-05-25T14:30:00'."""
    try:
        h, m = off.split(".")
        h = int(h)
        m = int(m)
        # VELO times are BST afternoon: 1-9 maps to 13:00-21:00, else morning
        if 1 <= h <= 9:
            h += 12
        return f"{race_date}T{h:02d}:{m:02d}:00"
    except Exception:
        return race_date + "T00:00:00"


def sb_upsert(path: str, data: dict | list, on_conflict: str) -> bool:
    sep = "&" if "?" in path else "?"
    url = f"{SB_URL}/rest/v1{path}{sep}on_conflict={on_conflict}"
    body = json.dumps(data).encode()
    headers = {**SB_HEADERS, "Prefer": "resolution=merge-duplicates,return=minimal"}
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as e:
        print(f"  [SB UPSERT FAIL] {path}: {e}")
        return False


def _load_three_option_summary(race_date: str) -> dict:
    """Load WIN/PLACE/LONGSHOT role metrics for the day.

    Source of truth is old_velo_role_evaluation_{tag}.json, written by
    evaluate_old_velo_three_option_card.py at EOD (Step 11B) once results
    exist. The three-option CARD itself is built pre-race in the morning, so
    its own role_metrics are zero by construction — reading the card was why
    this block reported WIN/PLACE/LONGSHOT n=0 every day and hid the LONGSHOT
    lane's 2026-09-01 +23.1% ROI from the EOD learning loop entirely.

    The card is kept only as a last-resort fallback so the shape of the
    artifact never changes; when it is the source, or when every role comes
    back with n=0, the summary says so out loud instead of publishing
    zeros that read like a real measurement.
    """
    tag = race_date.replace("-", "_")
    eval_path = ROOT / "data" / "reports" / f"old_velo_role_evaluation_{tag}.json"
    card_path = ROOT / "data" / "reports" / f"old_velo_three_option_card_{tag}.json"

    if eval_path.exists():
        src_path, source = eval_path, "role_evaluation"
    elif card_path.exists():
        src_path, source = card_path, "frozen_card_pre_race"
    else:
        return {"available": False, "source": None,
                "reason": "NO_ROLE_EVALUATION_AND_NO_CARD"}

    try:
        payload = json.loads(src_path.read_text(encoding="utf-8"))
        metrics = payload.get("role_metrics", {})
        summary = {"available": True, "source": source,
                   "source_path": str(src_path.relative_to(ROOT)), "roles": {}}
        for role, m in metrics.items():
            n = m.get("evaluated", 0)
            summary["roles"][role] = {
                "n": n,
                "wins": m.get("wins", 0),
                "frames": m.get("frames", 0),
                "sr": round(m["wins"] / n, 4) if n else 0,
                "frame_rate": round(m["frames"] / n, 4) if n else 0,
                "roi": m.get("roi"),
            }
        evaluated_total = sum(r["n"] for r in summary["roles"].values())
        summary["evaluated_total"] = evaluated_total
        if evaluated_total == 0:
            summary["status"] = "UNEVALUATED"
            summary["reason"] = (
                "ROLE_EVAL_MISSING_RAN_ON_PRE_RACE_CARD" if source == "frozen_card_pre_race"
                else "ROLE_EVAL_PRESENT_BUT_JOINED_NOTHING"
            )
        else:
            summary["status"] = "EVALUATED"
            summary["reason"] = None
        return summary
    except Exception as exc:
        return {"available": False, "source": source,
                "reason": f"ROLE_EVAL_READ_FAILED: {type(exc).__name__}"}


# SIGMA-26: verdict select clause used by STEP 1 to build predictions[race_id].
# predicted_field_size and race_type were added here so the enrichment helpers
# below actually receive them — without this, extraction would silently return
# None forever regardless of what's persisted on velo_verdicts. verdict_id is
# intentionally not included — out of scope for this mission.
SIGMA_VERDICT_SELECT_COLUMNS = (
    "race_id,top_rank_horse_id,velo_prime_prob,decision_tier,confidence_level,"
    "generated_at,full_analysis,assigned_product,predicted_field_size,race_type"
)


# ── SIGMA-26 dry-run enrichment (pick_sp / field_size / race_type) ───────────
# Pure helpers — no Supabase access, no side effects. Extract from a verdict
# row (as returned by the /velo_verdicts select in STEP 1) so tests can verify
# behaviour without hitting the network. verdict_id is explicitly out of scope
# for this mission — see SIGMA-25/26 operator briefs.


def _extract_pick_sp_from_prediction(prediction: dict) -> float | None:
    """Find the top-ranked runner in full_analysis.predictions and return its sp_dec.

    Returns None if the verdict, its full_analysis, its predictions list, the
    matching runner, or the sp_dec value itself is missing — never raises.
    """
    if not prediction:
        return None
    top_horse_id = prediction.get("top_rank_horse_id")
    if not top_horse_id:
        return None
    full = prediction.get("full_analysis") or {}
    preds_list = full.get("predictions") or []
    for runner in preds_list:
        if runner.get("horse_id") == top_horse_id:
            sp = runner.get("sp_dec")
            if sp is None:
                return None
            try:
                return float(sp)
            except (TypeError, ValueError):
                import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_results_sigma.py')
                return None
    return None


def _extract_top_pick_name_from_prediction(prediction: dict | None) -> str | None:
    """Resolve the persisted top-pick name without guessing.

    Production verdicts store runner rows under
    ``full_analysis["predictions"]``.  Older artifacts may store the runner
    list directly, or serialize either shape as JSON.  Sigma previously
    treated the dictionary itself as the runner list, so every cloud-only
    verdict fell through to ``"?"`` even though the horse ID and name were
    present in the persisted row.

    Match the declared ``top_rank_horse_id`` first.  The first-row fallback is
    retained only for legacy rows where the ID is absent; no synthetic name is
    invented.
    """
    if not prediction:
        return None

    full_analysis = prediction.get("full_analysis")
    if isinstance(full_analysis, str):
        try:
            full_analysis = json.loads(full_analysis)
        except (TypeError, ValueError, json.JSONDecodeError):
            import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_results_sigma.py')
            return None

    if isinstance(full_analysis, dict):
        selections = full_analysis.get("predictions") or []
    elif isinstance(full_analysis, list):
        selections = full_analysis
    else:
        selections = []

    selections = [row for row in selections if isinstance(row, dict)]
    if not selections:
        return None

    top_horse_id = str(prediction.get("top_rank_horse_id") or "")
    if top_horse_id:
        for selection in selections:
            selection_id = str(selection.get("horse_id") or selection.get("id") or "")
            if selection_id == top_horse_id:
                return (
                    selection.get("horse")
                    or selection.get("name")
                    or selection.get("horse_name")
                    or None
                )

    first = selections[0]
    return first.get("horse") or first.get("name") or first.get("horse_name") or None


def _extract_field_size_from_prediction(prediction: dict) -> int | None:
    """Read the persisted field size from a verdict row.

    Source: velo_verdicts.predicted_field_size (SIGMA-25 confirmed-persisted
    source). Returns None if absent — never invented.
    """
    if not prediction:
        return None
    size = prediction.get("predicted_field_size")
    if size is None:
        return None
    try:
        return int(size)
    except (TypeError, ValueError):
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_results_sigma.py')
        return None


def _extract_race_type_from_prediction(prediction: dict) -> str | None:
    """Read the persisted race_type from a verdict row.

    Source: velo_verdicts.race_type, populated by SIGMA-26's persistence patch
    (app/services/velo_prime_service.py::_build_race_type_fields). Rows written
    before that patch will have race_type = None — returns None, never invented.
    """
    if not prediction:
        return None
    return prediction.get("race_type") or None

def _extract_confidence_level_from_prediction(prediction: dict) -> str | None:
    """Read the confidence_level from a verdict row.
    
    Source: velo_verdicts.confidence_level (high/normal/low). Returns None if
    absent - never invented.
    """
    if not prediction:
        return None
    return prediction.get("confidence_level") or None



def _build_sigma_row(
    race_id: str,
    race_date: str,
    course: str,
    off_time: str | None,
    outcome: str,
    decision_tier: str | None,
    miss_reason: str | None,
    top_pick_position,
    actual_winner_id,
    actual_winner_name: str | None,
    actual_winner_sp: float | None,
    notes: str,
    prediction: dict | None = None,
) -> dict:
    """Build the sigma_audits upsert payload.

    Identical to the pre-SIGMA-26 inline dict for all existing keys — the
    known-good actual_winner_sp/winner_sp path is untouched. Adds pick_sp,
    field_size, and race_type as dry-run enrichment when `prediction` (the
    verdict row from predictions[race_id]) supplies them.

    Missing sources OMIT the key entirely rather than writing None. This is an
    upsert into sigma_audits — writing an explicit null for a key that already
    has a good value on an earlier run would overwrite it. Omitting the key
    leaves any existing Supabase value untouched. verdict_id is intentionally
    not included — out of scope for this mission.
    """
    row = {
        "race_id": race_id,
        "date": race_date,
        "track": course,
        "off_time": off_time,
        "event_type": "sigma_reconciliation",
        "outcome": outcome,
        "decision_tier": decision_tier,
        "miss_reason": miss_reason,
        "top_pick_position": top_pick_position,
        "top_strike_correct": (top_pick_position == 1) if top_pick_position is not None else None,
        "actual_winner_id": actual_winner_id,
        "actual_winner_name": actual_winner_name,
        "actual_winner_sp": actual_winner_sp,
        "notes": notes,
    }
    pick_sp = _extract_pick_sp_from_prediction(prediction)
    if pick_sp is not None:
        row["pick_sp"] = pick_sp

    field_size = _extract_field_size_from_prediction(prediction)
    if field_size is not None:
        row["field_size"] = field_size

    race_type = _extract_race_type_from_prediction(prediction)
    if race_type is not None:
        row["race_type"] = race_type

    confidence_level = _extract_confidence_level_from_prediction(prediction)
    if confidence_level is not None:
        row["confidence_level"] = confidence_level

    return row


# ── main ─────────────────────────────────────────────────────────────────────


def main():
    os.environ.pop("_ACTIVE_SIGMA_RUN_ID", None)
    parser = argparse.ArgumentParser()
    # Racing API is decommissioned for live use (ONE_TRUTH law, 2026-06-10).
    # cache = data/results/rp_results_{date}.json from parse_rp_results_capture.
    parser.add_argument("--source", default="cache")
    parser.add_argument("--date", default=None)
    parser.add_argument("--min-coverage", type=float, default=None,
                        help="Override completeness gate threshold (0-1). Use when Irish/blocked venues are known to be inaccessible.")
    parser.add_argument("--no-notify", action="store_true",
                        help="Suppress all Telegram sends (abort/gate/hits/misses/frames/final reports). "
                             "Runs the full official Sigma reconciliation, writes all local/Supabase "
                             "artifacts exactly as normal; only the Telegram send is skipped.")
    parser.add_argument(
        "--verify-only", action="store_true",
        help="Reconcile frozen verdicts against the dated RP cache without publishing, "
             "creating a run, or writing settlement or learning state.",
    )
    args = parser.parse_args()
    if args.verify_only and (not args.date or args.source != "cache" or args.min_coverage is not None):
        parser.error("--verify-only requires an explicit date, source=cache, and the canonical coverage gate")
    global NO_NOTIFY
    NO_NOTIFY = args.no_notify or args.verify_only
    race_date = args.date or TODAY
    from scripts.ops.eod_replay_hold import HELD_EOD_DATES

    if race_date in HELD_EOD_DATES:
        raise SystemExit(f"EOD_REPLAY_HELD:{race_date}")
    _display_date = datetime.strptime(race_date, "%Y-%m-%d").strftime("%d %b %Y")
    run_id = None if args.verify_only else _open_sigma_run(race_date)
    os.environ["_ACTIVE_SIGMA_RUN_ID"] = run_id or ""

    print(f"\nVELO RESULTS + SIGMA — {race_date}")
    print("=" * 60)

    # ── PREFLIGHT GATE ────────────────────────────────────────────────────────
    print("\nPREFLIGHT")
    from src.preflight import preflight_or_die

    preflight_or_die(
        tg_fn=tg,
        require_telegram=not NO_NOTIFY,
        settlement=True,  # results are graded from RP; FormFav freshness gates scoring only
    )  # exits with sys.exit(1) on FAIL
    # ─────────────────────────────────────────────────────────────────────────

    # ── STEP 1: Load today's predictions from Supabase ────────────────────────
    print("\nSTEP 1: Load predictions from velo_verdicts")
    # Resolve by race_id membership via the shared loader, never by a
    # generated_at window. generated_at is WRITE time, not race date: the three
    # hand-rolled windows this replaces (same-day, +12h overnight, prev-day
    # lookback) were the documented bug signature, and their overnight branch
    # additionally filtered on `date_tag in race_id` — a test that only holds
    # for the legacy date-tagged id scheme (velo_20260731_...). race_ids have
    # been raw numeric RP ids ("924006") since ed7d4a9 (2026-07-25), which
    # contain no date substring, so the branch discarded every row it found and
    # aborted the whole day with "Predictions loaded: 0" for anything scored
    # after midnight UTC — every evening-before and recovery run. Caught
    # 2026-08-01 recovering 2026-07-31: 49 races, 49 verified Supabase writes,
    # 0 loaded. ed7d4a9 migrated run_multimodel_sigma.py (Step 12B) but not
    # this file; see docs/current/ONE_TRUTH.md, "generated_at write-date-vs-
    # race-date bug class". Regression cover: tests/test_verdict_loader.py.
    verdicts_raw, verdict_load_method = load_verdicts(
        race_date, select=SIGMA_VERDICT_SELECT_COLUMNS
    )
    if verdict_load_method != "race_id":
        print(f"  [WARN] verdicts resolved via degraded path: {verdict_load_method}")

    print(f"  Predictions loaded: {len(verdicts_raw)} (method={verdict_load_method})")
    if not verdicts_raw:
        print("  ABORT: no predictions found for this date")
        tg(f"VELO SIGMA ABORT — {race_date}\nNo predictions found in velo_verdicts.")
        _close_sigma_run(run_id, status="FAIL", error="NO_PREDICTIONS_FOUND_FOR_DATE")
        sys.exit(1)

    # Filter: only keep verdicts whose race_id contains today's date (YYYYMMDD).
    # Verdicts for prior days can appear if generated_at falls on today (overnight runs).
    # Skip filter when race_ids are pure numerics (RP race_id format — no date embedded).
    _date_tag = race_date.replace("-", "")  # e.g. "20260530"
    _pre_filter = len(verdicts_raw)
    _has_formatted_ids = any(not str(v.get("race_id", "")).isdigit() for v in verdicts_raw)
    if _has_formatted_ids:
        # Keep if it has the date tag OR if it's a pure numeric ID (likely primary run)
        verdicts_raw = [
            v for v in verdicts_raw 
            if _date_tag in str(v.get("race_id", "")) or str(v.get("race_id", "")).isdigit()
        ]
    if len(verdicts_raw) < _pre_filter:
        print(f"  [INFO] Filtered {_pre_filter - len(verdicts_raw)} verdicts with wrong date in race_id")

    # ── Gap 2: resolve pick horse names from velo_verdicts.selections ─────────
    # Primary source: Supabase velo_verdicts.selections JSON array.
    # Fallback: local backup JSON (flagged with [fallback] tag).
    horse_names: dict = {}

    # Build local backup index first (used as fallback below)
    backup = ROOT / "data" / f"velo_prime_verdicts_{race_date.replace('-', '_')}.json"
    local_backup: dict = {}
    if backup.exists():
        try:
            for r in json.loads(backup.read_text()):
                top = r.get("top", {})
                local_backup[r["race_id"]] = {
                    "horse": top.get("horse", "?"),
                    "course": r.get("course", "?"),
                    "off_time": r.get("off_time", "?"),
                }
        except Exception as e:
            print(f"  [WARN] local backup JSON unreadable: {e}")

    # Build lookup: race_id -> verdict row (keep latest generated_at if duplicates exist)
    predictions: dict = {}
    degraded_count = 0
    
    # Authoritative list of race IDs for today comes from local backup
    today_race_ids = set(local_backup.keys()) if local_backup else set()
    duplicate_alias_ids = _duplicate_alias_race_ids(local_backup)
    if duplicate_alias_ids:
        print(
            f"  [INFO] excluded {len(duplicate_alias_ids)} synthetic aliases shadowed by canonical RP races: "
            f"{', '.join(sorted(duplicate_alias_ids))}"
        )

    for v in verdicts_raw:
        rid = str(v["race_id"])
        # If we have a local backup, only process IDs that are in it.
        # This filters out shadow runs (formatted IDs) and prior day's numeric IDs.
        if today_race_ids and rid not in today_race_ids:
            continue
        if rid in duplicate_alias_ids:
            continue
            
        # ── Learning Block Detection ──────────────────────────────────────────
        # Check if the run was feature-degraded (>80% of core features missing)
        try:
            full = v.get("full_analysis") or {}
            preds_list = full.get("predictions") or []
            if preds_list:
                excluded = preds_list[0].get("excluded_from_ensemble") or []
                if "improvement_score" in excluded or "market_deception_score" in excluded:
                    degraded_count += 1
        except Exception:
            import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_results_sigma.py')
            pass

        if rid not in predictions:
            predictions[rid] = v
        else:
            # Keep the row with the latest generated_at
            existing_ts = predictions[rid].get("generated_at") or ""
            new_ts = v.get("generated_at") or ""
            if new_ts > existing_ts:
                if (predictions[rid].get("top_rank_horse_id") or "") != (v.get("top_rank_horse_id") or ""):
                    print(f"  [WARN] multiple conflicting verdicts for {rid}, using latest generated_at")
                predictions[rid] = v
    
    is_degraded_day = (degraded_count / len(predictions)) > 0.80 if predictions else False
    if is_degraded_day:
        print(f"  ⚠ LEARNING BLOCK: {degraded_count}/{len(predictions)} verdicts are FEATURE_DEGRADED.")
        print("  ⚠ Sigma will reconcile results but will NOT update learned_patterns.")
    else:
        print(f"  Feature integrity: OK ({len(predictions) - degraded_count}/{len(predictions)} full features)")

    excluded_predictions: dict[str, str] = {}
    for rid in list(predictions.keys()):
        course = _norm_course(local_backup.get(rid, {}).get("course", ""))
        if course in EXCLUDED_SIGMA_COURSES:
            excluded_predictions[rid] = local_backup.get(rid, {}).get("course", course)
            predictions.pop(rid, None)
    if excluded_predictions:
        print(
            f"  [INFO] excluded unsupported courses from Sigma universe: "
            f"{len(excluded_predictions)} races "
            f"({', '.join(sorted(set(excluded_predictions.values())))})"
        )

    for rid, v in predictions.items():
        pick_name = _extract_top_pick_name_from_prediction(v)

        if pick_name:
            horse_names[rid] = {
                "horse": pick_name,
                "course": "?",  # not in velo_verdicts; filled from results lookup below
                "off_time": "?",
                "from_db": True,
            }
        else:
            # Fallback to local JSON backup
            fb = local_backup.get(rid)
            if fb:
                print(f"  [WARN] pick name from local fallback for race {rid}")
                horse_names[rid] = {
                    "horse": fb["horse"],
                    "course": fb.get("course", "?"),
                    "off_time": fb.get("off_time", "?"),
                    "from_db": False,
                }
            else:
                horse_names[rid] = {"horse": "?", "course": "?", "off_time": "?", "from_db": False}
    # ── STEP 2: Load results ─────────────────────────────────
    print("\nSTEP 2: Load results")
    source = "cache"  # Racing API not live — api only when explicitly requested
    for i, arg in enumerate(sys.argv):
        if arg == "--source" and i+1 < len(sys.argv): source = sys.argv[i+1]
    if source == "api":
        print("  WARNING: --source api uses the DECOMMISSIONED Racing API (ONE_TRUTH law 2026-06-10).")
    
    if source == "cache":
        results_path = ROOT / "data" / "results" / f"rp_results_{race_date.replace('-', '_')}.json"
        print(f"  Loading from cache: {results_path}")
        if not results_path.exists():
             print(f"  FAILED: local results not found at {results_path}")
             _close_sigma_run(run_id, status="FAIL", error=f"LOCAL_RESULTS_NOT_FOUND:{results_path.name}")
             sys.exit(1)
        import json as _json
        _raw = _json.loads(results_path.read_text())
        # Handle SL scraper format: {"results": [...]} wrapper
        results_list = _raw if isinstance(_raw, list) else _raw.get("results", [])
        # Normalise SL-format results: derive winner/top3/off_time if missing
        for _r in results_list:
            if "winner_id" not in _r and "runners" in _r:
                _DNF = {"NR","WD","PU","F","BD","UR","SU","RO","REF","DSQ",""}
                def _pos(x):
                    p = str(x.get("position","")).strip()
                    return int(p) if p.isdigit() else 999
                _sorted = sorted(_r["runners"], key=_pos)
                _top3 = [x for x in _sorted if str(x.get("position","")).strip() in ("1","2","3")]
                _w = _top3[0] if _top3 else {}
                _r["winner_id"]    = _w.get("horse_id","")
                _r["winner_name"]  = _w.get("horse","")
                _r["winner_horse"] = _w.get("horse","")
                _r["winner_sp"]    = _w.get("sp_dec", 0)
                _r["top3_ids"]     = [x.get("horse_id","") for x in _top3]
                _r["top3_names"]   = [x.get("horse","") for x in _top3]
                _r["full_runners"] = _r["runners"]
            # Ensure 24h off_time for course-time fallback (SL uses H.MM 12h)
            # Also handles RP results where off_time key exists but value is None
            if not _r.get("off_time"):
                _off = str(_r.get("off",""))
                try:
                    _h, _m = map(int, _off.split("."))
                    if _h < 11:
                        _h += 12
                    _r["off_time"] = f"{_h:02d}.{_m:02d}"
                except Exception:
                    _r["off_time"] = _off
        # Racing Post does not publish result pages for cancelled/abandoned
        # races.  A date-scoped sidecar may therefore add only authoritative
        # non-results from the authenticated RP date index.  This is an
        # identity/completeness aid, never a substitute result or a threshold
        # bypass.
        _non_result_path = ROOT / "data" / "results" / f"rp_non_results_{race_date.replace('-', '_')}.json"
        if _non_result_path.exists():
            _allowed_rp_host = {"racingpost.com", "www.racingpost.com"}

            def _valid_rp_url(value: object) -> bool:
                try:
                    parsed = urlparse(str(value or ""))
                    return parsed.scheme == "https" and parsed.hostname in _allowed_rp_host
                except Exception:
                    import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_results_sigma.py')
                    return False

            try:
                _non_result_raw = _json.loads(_non_result_path.read_text(encoding="utf-8"))
            except Exception as _exc:
                _msg = f"invalid Racing Post non-result sidecar JSON: {_exc}"
                print(f"  FAILED: {_msg}")
                _close_sigma_run(run_id, status="FAIL", error=_msg)
                sys.exit(1)

            _sidecar_errors: list[str] = []
            if not isinstance(_non_result_raw, dict):
                _sidecar_errors.append("sidecar root must be an object")
            elif _non_result_raw.get("source") != "racing_post":
                _sidecar_errors.append("source must be racing_post")
            elif _non_result_raw.get("date") != race_date:
                _sidecar_errors.append("date does not match requested race date")
            elif not _valid_rp_url(_non_result_raw.get("source_url")):
                _sidecar_errors.append("source_url must be an HTTPS Racing Post URL")
            _source_hash = _non_result_raw.get("source_html_sha256") if isinstance(_non_result_raw, dict) else None
            if not isinstance(_source_hash, str) or len(_source_hash) != 64 or any(
                ch not in "0123456789abcdefABCDEF" for ch in _source_hash
            ):
                _sidecar_errors.append("source_html_sha256 must be a 64-character hex digest")
            _capture_dir_value = _non_result_raw.get("capture_dir") if isinstance(_non_result_raw, dict) else None
            _capture_dir = Path(str(_capture_dir_value or ""))
            if not _capture_dir.is_absolute():
                _capture_dir = ROOT / _capture_dir
            if not _capture_dir.is_dir():
                _sidecar_errors.append("capture_dir must exist and contain the authenticated RP index capture")
            elif isinstance(_source_hash, str) and len(_source_hash) == 64:
                try:
                    _capture_hashes = {
                        hashlib.sha256(_path.read_bytes()).hexdigest()
                        for _path in _capture_dir.glob("*.html")
                    }
                    if _source_hash.lower() not in _capture_hashes:
                        _sidecar_errors.append("source_html_sha256 does not match any captured RP index HTML")
                except Exception as _exc:
                    _sidecar_errors.append(f"could not verify captured RP index HTML: {_exc}")

            _sidecar_entries = _non_result_raw.get("entries", []) if isinstance(_non_result_raw, dict) else []
            if not isinstance(_sidecar_entries, list) or not _sidecar_entries:
                _sidecar_errors.append("entries must be a non-empty list")

            _prediction_ids = {str(_rid) for _rid in predictions}
            _existing_result_ids = {str(_r.get("race_id")) for _r in results_list if _r.get("race_id")}
            _seen_non_result_ids: set[str] = set()
            _validated_non_results: list[dict] = []
            for _entry in (_sidecar_entries if isinstance(_sidecar_entries, list) else []):
                if not isinstance(_entry, dict):
                    _sidecar_errors.append("each sidecar entry must be an object")
                    continue
                _rid = str(_entry.get("race_id") or "").strip()
                _status = str(_entry.get("status") or "").upper()
                if not _rid.isdigit():
                    _sidecar_errors.append(f"invalid race_id: {_rid!r}")
                if _rid in _seen_non_result_ids:
                    _sidecar_errors.append(f"duplicate sidecar race_id: {_rid}")
                _seen_non_result_ids.add(_rid)
                if _rid not in _prediction_ids:
                    _sidecar_errors.append(f"sidecar race_id not present in scored predictions: {_rid}")
                if _rid in _existing_result_ids:
                    _sidecar_errors.append(f"sidecar race_id duplicates a parsed result: {_rid}")
                if _status not in {"ABANDONED", "CANCELLED", "VOID"}:
                    _sidecar_errors.append(f"invalid non-result status for {_rid}: {_status!r}")
                if _entry.get("is_abandoned") is not True:
                    _sidecar_errors.append(f"{_rid} is_abandoned must be true")
                if _entry.get("is_result") is not False:
                    _sidecar_errors.append(f"{_rid} is_result must be false")
                if _entry.get("full_result_available") is not False:
                    _sidecar_errors.append(f"{_rid} full_result_available must be false")
                if _entry.get("runners_count") != 0:
                    _sidecar_errors.append(f"{_rid} runners_count must be zero")
                if not _valid_rp_url(_entry.get("full_result_link")):
                    _sidecar_errors.append(f"{_rid} full_result_link must be an HTTPS Racing Post URL")
                if _rid and _rid not in _existing_result_ids:
                    _validated_non_results.append(
                        {
                            "race_id": _rid,
                            "course": _entry.get("course", ""),
                            "off": _entry.get("off", ""),
                            "off_time": _entry.get("off", ""),
                            "race_time_raw": _entry.get("race_time_raw"),
                            "race_name": _entry.get("race_name", ""),
                            "going": _entry.get("going", "Abandoned"),
                            "status": _status,
                            "race_status_code": _entry.get("race_status_code"),
                            "official_non_result": True,
                            "is_abandoned": True,
                            "full_result_available": False,
                            "runners_count": 0,
                            "runners": [],
                            "full_runners": [],
                            "winner_id": "",
                            "winner_name": "",
                            "winner_horse": "",
                            "winner_sp": 0,
                            "top3_ids": [],
                            "top3_names": [],
                            "source": "racing_post_date_index",
                            "source_url": _entry.get("full_result_link"),
                        }
                    )

            if _sidecar_errors:
                _msg = "invalid Racing Post non-result sidecar: " + "; ".join(_sidecar_errors[:8])
                print(f"  FAILED: {_msg}")
                _close_sigma_run(run_id, status="FAIL", error=_msg)
                sys.exit(1)
            results_list.extend(_validated_non_results)
            print(f"  Official RP non-results loaded: {len(_validated_non_results)}")
        print(f"  Results loaded: {len(results_list)}")
    else:
        print("  Fetching from API...")
        results_list = []
        skip = 0
        page_size = 50
        while True:
            d = racing_get(f"/results?start_date={race_date}&end_date={race_date}&limit={page_size}&skip={skip}")
            page = d if isinstance(d, list) else d.get("results", [])
            results_list.extend(page)
            if len(page) < page_size: break
            skip += page_size
    # ── STEP 3: Reconcile ─────────────────────────────────────────────────────
    print("\nSTEP 3: Reconcile predictions vs actuals")
    results_by_id = {str(r.get("race_id")): r for r in results_list if r.get("race_id")}
    results_by_id = {str(r.get("race_id")): r for r in results_list if r.get("race_id")}
    # Also index by normalised 24h-underscore race_id so SL 12h-period IDs match VELO prediction IDs.
    # e.g. rp_CAR_20260530_1.30 → rp_CAR_20260530_13_30
    import re as _re_id
    for _r in results_list:
        _rid = str(_r.get("race_id",""))
        _m = _re_id.match(r"(rp_[A-Z]+_\d{8})_(\d+)\.(\d{2})$", _rid)
        if _m:
            _h, _mn = int(_m.group(2)), int(_m.group(3))
            if _h < 11: _h += 12
            _norm_rid = f"{_m.group(1)}_{_h:02d}_{_mn:02d}"
            if _norm_rid not in results_by_id:
                results_by_id[_norm_rid] = _r

    # Secondary index keyed by (norm_course, off_time) for course-time fallback.
    results_by_course_time: dict = {}
    for r in results_list:
        c = _norm_course(r.get("course", "") or r.get("course_name", ""))
        ot = r.get("off_time", "")
        if c and ot:
            results_by_course_time[(c, ot)] = r

    hits = []  # top pick won
    frames = []  # top pick placed top 3
    misses = []  # top pick outside top 3
    no_result = []  # race result not found
    non_runners = []  # predicted horse did not participate (NR/WD only)
    non_results = []  # official RP cancellation/abandonment/void — excluded from stats
    all_matched = []

    timing_exclusions: dict[str, str] = {}
    race_times = {
        str(row["race_id"]): (row.get("raw") or {}).get("race_time")
        for row in sb_get(f"/races?date=eq.{race_date}&select=race_id,raw")
        if row.get("race_id")
    }

    for race_id, pred in predictions.items():
        predicted_horse_id = str(pred.get("top_rank_horse_id", "") or "")
        vpp = pred.get("velo_prime_prob", 0)
        info = horse_names.get(race_id, {})
        
        # ── Step 3.1: Race Reconciliation (ID-First) ──────────────────────────
        result = results_by_id.get(race_id)
        provenance = "UNRESOLVED"
        via_course_time = False

        if result:
            provenance = "MATCH_EXACT_ID"
        else:
            # Fallback: match by course + off_time
            fb = local_backup.get(race_id, {})
            fb_course = _canonical_course(fb.get("course", ""))
            fb_off = fb.get("off_time", "")
            if fb_course and fb_off:
                for bst_cand in _candidate_bst_times(fb_off):
                    result = results_by_course_time.get((fb_course, bst_cand))
                    if result:
                        provenance = "MATCH_COURSE_TIME"
                        via_course_time = True
                        break
        
        if not result:
            no_result.append(race_id)
            continue

        # Official RP non-results have no runners or winner and must be
        # resolved for coverage while remaining outside win/frame statistics.
        result_status = str(result.get("status") or "").upper()
        if (
            result.get("official_non_result")
            or result.get("is_abandoned")
            or result_status in {"ABANDONED", "CANCELLED", "VOID"}
        ):
            non_results.append(race_id)
            print(
                f"  [NON_RESULT] {race_id}: {result.get('course','')} "
                f"{result.get('off','')} — {result_status}"
            )
            continue

        # ── Step 3.2: Integrity Gate ──────────────────────────────────────────
        if not predicted_horse_id and not info.get("horse"):
            print(f"  [SKIP] {race_id}: no horse_id and no name — unresolvable")
            no_result.append(race_id)
            continue

        # ── Step 3.3: Horse Reconciliation (ID-First) ─────────────────────────
        horse_result = None
        
        # 1. Match by exact horse_id
        if predicted_horse_id:
            for runner in (result.get("full_runners") or []) + (result.get("runners") or []):
                if str(runner.get("horse_id")) == predicted_horse_id:
                    horse_result = runner
                    provenance += "_HID"
                    break
        
        # Never override a frozen official ID with a different horse's name.
        if not horse_result and not predicted_horse_id and info.get("horse"):
            pred_name_norm = _norm_course(info["horse"]) # reuse course norm for basic string cleaning
            for runner in result.get("full_runners", result.get("runners", [])):
                if _norm_course(runner.get("horse", "")) == pred_name_norm:
                    horse_result = runner
                    provenance += "_NAME"
                    break
        
        if not horse_result:
            reason = _absent_sigma_subject(result, predicted_horse_id, info.get("horse"))
            if reason == "NON_RUNNER":
                non_runners.append(race_id)
            else:
                no_result.append(race_id)
            print(f"  [{reason}] {race_id}: frozen horse {predicted_horse_id or info.get('horse')} excluded")
            continue

        # ── Step 3.4: Non-runner check ────────────────────────────────────────
        pos = str(horse_result.get("position", "")).strip().upper()
        if pos in {"NR", "WD", "NON-RUNNER", "NON RUNNER"} or horse_result.get("non_runner") is True:
            non_runners.append(race_id)
            print(f"  [NR] {race_id}: {info.get('horse','?')} — pos={pos or 'NR'} — excluded")
            continue
        if runner_outcome_status(pos) not in {"FINISHED", "TERMINAL"}:
            print(f"  [WARN] {race_id}: matched horse has no verified starter outcome")
            no_result.append(race_id)
            continue

        timing_block = preoff_block(
            race_date, pred.get("generated_at"), race_times.get(race_id), result.get("actual_off_at")
        )
        if timing_block:
            timing_exclusions[race_id] = timing_block
            print(f"  [{timing_block}] {race_id}: result matched; prediction excluded")
            continue

        # ── Step 3.5: Outcomes ────────────────────────────────────────────────
        # Use horse_result to determine WIN/PLACE status
        is_hit = pos == "1"
        is_frame = pos in ("1", "2", "3")
        
        miss_class = "n/a"
        if is_hit:
            hits.append(race_id)
            outcome = "WIN"
        elif is_frame:
            frames.append(race_id)
            outcome = "PLACED"
        else:
            outcome = "MISS"
            winner_sp = float(result.get("winner_sp") or 0)
            if winner_sp > 0 and winner_sp <= 3.0: miss_class = "short_fav_won"
            elif winner_sp > 10.0: miss_class = "outsider_won"
            else: miss_class = "mid_priced_won"
            misses.append(race_id)

        _assigned_product = pred.get("assigned_product") or predictions.get(race_id, {}).get("assigned_product") or "UNKNOWN"
        _ew_outcome: str | None = None
        if _assigned_product == "EW_CANDIDATE":
            if is_hit:
                _ew_outcome = "EW_WIN"
            elif is_frame:
                _ew_outcome = "EW_PLACE"
            else:
                _ew_outcome = "EW_MISS"

        all_matched.append(
            {
                "race_id": race_id,
                "course": result["course"],
                "off": result["off"],
                "predicted": info.get("horse", "?"),
                "predicted_id": predicted_horse_id,
                "reconciliation_provenance": provenance,
                "actual_winner": result.get("winner_id", "?"),
                "actual_name": result.get("winner_name") or result.get("winner_horse", "?"),
                "winner_sp": result.get("winner_sp", 0),
                "velo_prime_prob": vpp,
                "predicted_position": pos,
                "predicted_sp": horse_result.get("sp_dec", 0),
                "outcome": outcome,
                "miss_class": miss_class,
                "top3": result.get("top3_names", []),
                "assigned_product": _assigned_product,
                "ew_outcome": _ew_outcome,
            }
        )

        symbol = "WIN" if is_hit else ("PLACED" if is_frame else f"MISS({miss_class})")
        print(f"  {symbol:<25} {result['course']:<22} {result['off']}  pred={info.get('horse','?'):<30} [{provenance}]")


    total_matched = len(all_matched)
    total_hits = len(hits)
    total_frames = len(frames)
    total_misses = len(misses)
    total_nr = len(non_runners)
    total_non_results = len(non_results)
    total_resolved = total_matched + total_nr + total_non_results + len(timing_exclusions)
    strike_rate = total_hits / total_matched if total_matched else 0
    frame_rate = (total_hits + total_frames) / total_matched if total_matched else 0
    no_result_ct = len(no_result)

    print(
        f"\n  Matched: {total_matched}  No result: {no_result_ct}  "
        f"Non-runners excluded: {total_nr}  Official non-results: {total_non_results}"
    )
    print(f"  HITS:    {total_hits} ({strike_rate:.1%})")
    print(f"  FRAMES:  {total_frames}")
    print(f"  MISSES:  {total_misses}")
    print(f"  Strike rate: {strike_rate:.1%}")
    print(f"  Frame rate:  {frame_rate:.1%}")

    # Miss class breakdown
    miss_classes = {}
    for r in all_matched:
        if r["outcome"] == "MISS":
            mc = r["miss_class"]
            miss_classes[mc] = miss_classes.get(mc, 0) + 1

    # ── COMPLETENESS GATE ─────────────────────────────────────────────────────
    # Sigma must have >= 95% result coverage before any learning or final reporting.
    # Below threshold: write DIAGNOSTIC artifact only. NO sigma_audits. NO learning.
    # NO Telegram final. NO Council/Mission Control finalization.
    COMPLETENESS_THRESHOLD = args.min_coverage if args.min_coverage is not None else 0.95
    expected_races = len(predictions)
    coverage_ratio = total_resolved / expected_races if expected_races else 0
    is_incomplete = coverage_ratio < COMPLETENESS_THRESHOLD or bool(timing_exclusions)

    if args.verify_only:
        # The verification contract requires an exact identity-level disposition
        # for every pick, even where the production coverage floor is lower.
        blocked = is_incomplete or bool(no_result) or not total_matched
        print(json.dumps({
            "verification": "BLOCKED" if blocked else "VERIFIED_READ_ONLY",
            "date": race_date,
            "expected_predictions": expected_races,
            "evaluated_starters": total_matched,
            "wins": total_hits,
            "top_three": total_hits + total_frames,
            "confirmed_non_runner_race_ids": sorted(non_runners),
            "official_non_result_race_ids": sorted(non_results),
            "unresolved_race_ids": sorted(no_result),
            "prediction_timing_exclusions": timing_exclusions,
            "supabase_writes": False,
        }))
        return 2 if blocked else 0

    if is_incomplete:
        from math import ceil

        _needed = ceil(expected_races * COMPLETENESS_THRESHOLD)
        _status = "SIGMA_PREDICTION_TIMING_BLOCKED" if timing_exclusions else "SIGMA_RESULTS_INCOMPLETE_BLOCKED"
        _action = (
            "Retain the audit evidence. Do not regenerate missing pre-off predictions."
            if timing_exclusions else f"Obtain verified result coverage for all {expected_races} races."
        )
        _coverage_pct = f"{coverage_ratio:.1%}"
        print(f"\n{'=' * 60}")
        print("COMPLETENESS GATE — BLOCKED")
        print(f"  Expected races:  {expected_races}")
        print(f"  Resolved:        {total_resolved} ({_coverage_pct})")
        print(f"  Matched:         {total_matched}")
        print(f"  Non-runners:     {total_nr}")
        print(f"  Threshold:       {COMPLETENESS_THRESHOLD:.0%} (need >={_needed})")
        print(f"  Status:          {_status}")
        if timing_exclusions:
            print(f"  Prediction timestamp exclusions: {timing_exclusions}")
        print(f"  Learning:        BLOCKED")
        print(f"  Final reports:   BLOCKED")
        print(f"  Action:          {_action}")

        _gate_msg = (
            f"{_status} — {_display_date}\n"
            f"Expected: {expected_races} races scored\n"
            f"Resolved: {total_resolved} ({_coverage_pct}) — need ≥{_needed} ({COMPLETENESS_THRESHOLD:.0%})\n"
            f"Unmatched: {no_result_ct} races have no result\n"
            f"\nClassification: PARTIAL_RESULTS_DIAGNOSTIC_ONLY\n"
            f"Learning: BLOCKED\n"
            f"Final reports: BLOCKED\n"
            f"\nAction: {_action}"
        )
        tg(_gate_msg)

        _sigma_dir = ROOT / "data" / "sigma_results"
        _sigma_dir.mkdir(parents=True, exist_ok=True)
        _diag = {
            "date": race_date,
            "generated_at": utc_now_iso(),
            "sigma_status": "PARTIAL_RESULTS_DIAGNOSTIC_ONLY",
            "completeness_gate": "BLOCKED",
            "blocked_reason": _status,
            "expected_predictions": expected_races,
            "result_races_available": len(results_by_id),
            "resolved": total_resolved,
            "matched": total_matched,
            "non_runners": total_nr,
            "official_non_results": total_non_results,
            "non_result_races": non_results,
            "prediction_timing_exclusions": timing_exclusions,
            "coverage_ratio": round(coverage_ratio, 4),
            "threshold": COMPLETENESS_THRESHOLD,
            "no_result_count": no_result_ct,
            "learning_blocked": True,
            "telegram_final_blocked": True,
            "sigma_audits_written": 0,
            "learned_patterns": 0,
            "miss_classes": miss_classes,
            "diagnostic_rows": [
                {
                    "race_id": r["race_id"],
                    "course": r["course"],
                    "off": r["off"],
                    "predicted": r["predicted"],
                    "outcome": r["outcome"],
                    "velo_prime_prob": r["velo_prime_prob"] if r.get("velo_prime_prob") else None,
                    "vp_source": "supabase_velo_verdicts" if r.get("velo_prime_prob") else None,
                    "vp_provenance": "SUPABASE_VELO_VERDICTS" if r.get("velo_prime_prob") else "UNRECOVERABLE",
                    "vp_recovered": False,
                    "vp_missing_reason": None if r.get("velo_prime_prob") else "vp_not_in_supabase_verdict",
                    "miss_class": r.get("miss_class"),
                }
                for r in all_matched
            ],
        }
        _dated_path = _sigma_dir / f"sigma_results_{race_date.replace('-', '_')}.json"
        _dated_path.write_text(json.dumps(_diag, indent=2))
        print(f"\nDiagnostic artifact: {_dated_path}")
        print(f"{'=' * 60}")
        _close_sigma_run(run_id, status="FAIL", error=_status)
        sys.exit(2)

    # ── STEP 4: runner_results note ───────────────────────────────────────────
    # runner_results has FK constraints to races + horse_profiles tables.
    # It is populated by the ingestion spine from actual result feeds.
    # Sigma reconciliation data goes to sigma_audits instead — do not write here.
    print("\nSTEP 4: runner_results — skipped (FK-constrained table owned by ingestion spine)")

    # ── STEP 5: Sigma calculation ──────────────────────────────────────────────
    print("\nSTEP 5: Sigma analysis")

    # Calibration: average velo_prime_prob for hits vs misses
    hit_probs = [r["velo_prime_prob"] for r in all_matched if r["outcome"] == "WIN"]
    miss_probs = [r["velo_prime_prob"] for r in all_matched if r["outcome"] == "MISS"]
    avg_hit_prob = sum(hit_probs) / len(hit_probs) if hit_probs else 0
    avg_miss_prob = sum(miss_probs) / len(miss_probs) if miss_probs else 0

    # High-confidence picks (velo_prime_prob >= 0.30)
    high_conf = [r for r in all_matched if r["velo_prime_prob"] >= 0.30]
    high_hits = [r for r in high_conf if r["outcome"] == "WIN"]
    high_strike = len(high_hits) / len(high_conf) if high_conf else 0

    print(f"  avg prob (hits):    {avg_hit_prob:.4f}")
    print(f"  avg prob (misses):  {avg_miss_prob:.4f}")
    print(f"  high-conf picks:    {len(high_conf)} (prob>=0.30)")
    print(f"  high-conf strikes:  {len(high_hits)} ({high_strike:.1%})")

    # EW_CANDIDATE tracking
    ew_rows = [r for r in all_matched if r.get("assigned_product") == "EW_CANDIDATE"]
    win_only_rows = [r for r in all_matched if r.get("assigned_product") == "WIN_ONLY"]
    ew_placed = [r for r in ew_rows if r.get("ew_outcome") in ("EW_WIN", "EW_PLACE")]
    ew_won = [r for r in ew_rows if r.get("ew_outcome") == "EW_WIN"]
    ew_place_rate = len(ew_placed) / len(ew_rows) if ew_rows else 0
    win_only_hits = [r for r in win_only_rows if r.get("outcome") == "WIN"]
    win_only_sr = len(win_only_hits) / len(win_only_rows) if win_only_rows else 0
    print(f"\n  EW_CANDIDATE picks: {len(ew_rows)}")
    print(f"  EW_CANDIDATE place rate (top3): {ew_place_rate:.1%} ({len(ew_placed)}/{len(ew_rows)})")
    print(f"  EW_CANDIDATE wins: {len(ew_won)}")
    print(f"  WIN_ONLY picks: {len(win_only_rows)}")
    print(f"  WIN_ONLY SR: {win_only_sr:.1%} ({len(win_only_hits)}/{len(win_only_rows)})")

    # Doctrine patch: should we update sigma?
    sigma_note = ""
    if strike_rate >= 0.25:
        sigma_note = "ABOVE BASELINE — model calibration healthy"
    elif strike_rate >= 0.15:
        sigma_note = "AT BASELINE — review miss classes for pattern"
    else:
        sigma_note = "BELOW BASELINE — check miss_class distribution"

    # ── STEP 6: Persist sigma audit to Supabase ───────────────────────────────
    # Schema: race_id, date (date), track, outcome, miss_reason, top_pick_position,
    #         actual_winner_id, actual_winner_sp, notes, event_type, decision_tier
    # One row per race — insert (no unique key on run_date)
    print("\nSTEP 6: Persist sigma audit")
    sigma_ok = 0
    sigma_blocked_x = 0
    for row in all_matched:
        _tier_raw = predictions.get(row["race_id"], {}).get("decision_tier")
        if _tier_raw == "X":
            sigma_blocked_x += 1
            print(
                f"  [BLOCK] {row['race_id']}: tier X abstention — no selection to audit "
                f"(excluded from expected writes)"
            )
            continue

        miss_reason = row["miss_class"] if row["outcome"] == "MISS" else None

        # Canonical source: the parsed Racing Post result used for reconciliation.
        # Terminal starter outcomes remain NULL in the numeric position column.
        top_pos = None
        _pos_note = ""
        _canonical_pos = str(row.get("predicted_position") or "").strip().upper()
        if _canonical_pos.isdigit():
            top_pos = int(_canonical_pos)
        elif _canonical_pos:
            _pos_note = f"terminal_outcome={_canonical_pos}"
        else:
            _pos_note = "finishing_position_null"

        # Full-field RPD: read rpd_tag per runner from velo_verdicts.selections
        # Primary source: selections already stored by run_prime_today.py.
        # Runners absent from selections get rpd_tag=UNKNOWN.
        _pred_sel_raw = predictions.get(row["race_id"], {}).get("full_analysis")
        if isinstance(_pred_sel_raw, list):
            _pred_sel = _pred_sel_raw
        elif isinstance(_pred_sel_raw, str):
            try:
                _pred_sel = json.loads(_pred_sel_raw)
            except Exception:
                _pred_sel = []
        else:
            _pred_sel = []

        _sel_by_hid: dict = {}
        for _s in _pred_sel:
            if isinstance(_s, dict):
                _hid = _s.get("horse_id") or _s.get("id") or ""
                if _hid:
                    _sel_by_hid[_hid] = {
                        "rpd_tag": _s.get("rpd_tag"),
                        "rpd_confidence": _s.get("rpd_confidence"),
                        "rpd_evidence": _s.get("rpd_evidence_codes") or _s.get("rpd_evidence"),
                    }

        _result_race = results_by_id.get(row["race_id"], {})
        _full_runners = _result_race.get("full_runners") or _result_race.get("runners") or []
        _sorted_runners = sorted(
            [_r for _r in _full_runners if str(_r.get("position", "")).isdigit()], key=lambda _r: int(_r["position"])
        )
        full_field_rpd = []
        for _r in _sorted_runners:
            _rhid = _r.get("horse_id", "")
            _rpd = _sel_by_hid.get(_rhid, {})
            full_field_rpd.append(
                {
                    "pos": int(_r["position"]),
                    "horse": _r.get("horse", "?"),
                    "horse_id": _rhid,
                    "rpd_tag": _rpd.get("rpd_tag") or "UNKNOWN",
                    "rpd_confidence": _rpd.get("rpd_confidence"),
                    "rpd_evidence": _rpd.get("rpd_evidence"),
                }
            )

        _notes_summary = (
            f"pred={row['predicted']}"
            f" | prob={row['velo_prime_prob']:.4f} {sigma_note}"
            f" | winner_name={row['top3'][0] if row['top3'] else '?'}"
            f" | place2={row['top3'][1] if len(row['top3']) > 1 else 'unknown'}"
            f" | place3={row['top3'][2] if len(row['top3']) > 2 else 'unknown'}"
            + (f" | pos_note={_pos_note}" if _pos_note else "")
        )

        # Hard validate before write — non-canonical outcome raises ValueError (aborts row)
        try:
            validate_outcome(row["outcome"])
            _tier_raw = predictions.get(row["race_id"], {}).get("decision_tier")
            if _tier_raw:
                validate_tier(_tier_raw)
        except ValueError as _ve:
            print(f"  [CANON REJECT] {row['race_id']}: {_ve}")
            continue

        sigma_row = _build_sigma_row(
            race_id=row["race_id"],
            race_date=race_date,
            course=row["course"],
            off_time=row.get("off") or None,  # race start time
            outcome=row["outcome"],
            decision_tier=predictions.get(row["race_id"], {}).get("decision_tier"),
            miss_reason=miss_reason,
            top_pick_position=top_pos,
            actual_winner_id=row["actual_winner"],
            actual_winner_name=row.get("actual_name") or None,  # winner name
            actual_winner_sp=float(row["winner_sp"]) if row["winner_sp"] else None,
            notes=json.dumps(
                {
                    "summary": _notes_summary,
                    "full_field_rpd": full_field_rpd,
                }
            ),
            prediction=predictions.get(row["race_id"]),
        )
        if sb_upsert("/sigma_audits", sigma_row, "race_id"):
            sigma_ok += 1
    expected_audit_rows = total_matched - sigma_blocked_x
    if not _sigma_persistence_complete(total_matched, sigma_ok, expected_rows=expected_audit_rows):
        print(
            f"  FAIL: {sigma_ok}/{expected_audit_rows} sigma_audits rows written "
            f"({sigma_blocked_x} tier-X abstentions excluded); learning blocked"
        )
        _close_sigma_run(
            run_id, status="FAIL", error="SIGMA_AUDIT_PERSISTENCE_INCOMPLETE",
            races_processed=total_matched, results_processed=sigma_ok,
            expected_rows=expected_audit_rows,
        )
        sys.exit(1)
    print(
        f"  PASS: {sigma_ok}/{expected_audit_rows} sigma_audits rows written"
        + (f" ({sigma_blocked_x} tier-X abstentions excluded)" if sigma_blocked_x else "")
    )

    # ── STEP 7: Update learned_patterns for consistent hits ───────────────────
    # Schema: pattern_name (unique), description, confidence_level (numeric),
    #         first_observed, last_observed, is_active
    print("\nSTEP 7: Learned patterns")
    now_iso = utc_now_iso()
    patterns_saved = 0
    if is_degraded_day:
        print("  SKIPPED: Learning blocked due to FEATURE_DEGRADED status.")
    else:
        for r in all_matched:
            if r["outcome"] == "WIN" and r["velo_prime_prob"] >= 0.25:
                pattern = {
                    "pattern_name": f"prime_hit_{r['race_id']}",
                    "description": f"PRIME hit: {r['predicted']} @ prob={r['velo_prime_prob']:.4f} won {r['course']} {r['off']}",
                    "confidence_level": round(r["velo_prime_prob"], 4),
                    "first_observed": now_iso,
                    "last_observed": now_iso,
                    "is_active": True,
                    "occurrences": 1,
                    "successful_predictions": 1,
                    "success_rate": 1.0,
                }
                if sb_upsert("/learned_patterns", pattern, "pattern_name"):
                    patterns_saved += 1
        print(f"  Learned patterns saved: {patterns_saved}")

    # ── STEP 7b: Betting ledger write ─────────────────────────────────────────
    # For each B/C tier verdict with a matched result, write a ledger row.
    # Idempotent: race_ids already in ledger for this date are skipped explicitly.
    print("\nSTEP 7b: Betting ledger")
    STAKE = {"B": 10.0, "C": 5.0}
    ledger_ok = 0
    skip_reasons: dict = {
        "no_tier_match": 0,  # tier is A/D/X/null — not a betting tier
        "already_written": 0,  # race_id already in betting_ledger for this date
        "non_runner": 0,  # predicted horse absent from result set entirely
        "no_sp": 0,  # horse ran but sp_dec missing or ≤ 1.0
        "write_error": 0,  # DB upsert failed
    }

    # Get current bankroll tail — used as base for sequential bankroll
    try:
        bankroll_rows = sb_get("/betting_ledger?select=bankroll_after&order=placed_at.desc&limit=1")
        current_bankroll = float(bankroll_rows[0]["bankroll_after"]) if bankroll_rows else 1000.0
    except Exception:
        current_bankroll = 1000.0

    # Duplicate guard — load race_ids already written for this date
    try:
        existing_rows = sb_get(f"/betting_ledger?select=race_id&date=eq.{race_date}")
        existing_ledger_ids = {r["race_id"] for r in existing_rows}
    except Exception:
        existing_ledger_ids = set()

    # Build a lookup for decision_tier + confidence_level + generated_at from verdicts
    verdict_meta = {v["race_id"]: v for v in verdicts_raw}

    for row in all_matched:
        rid = row["race_id"]
        vmeta = verdict_meta.get(rid, {})
        tier = (vmeta.get("decision_tier") or "").upper()

        if tier not in STAKE:
            skip_reasons["no_tier_match"] += 1
            continue

        if rid in existing_ledger_ids:
            skip_reasons["already_written"] += 1
            print(f"    skip [already_written]: {row['predicted']} ({rid})")
            continue

        stake = STAKE[tier]
        # Step 3 already reconciled this row against the correct result race
        # (results_by_id is keyed on raw RP numeric race_id, not the rid scheme
        # used here, so re-deriving pred_sp via that map always misses).
        pred_sp = None
        try:
            pred_sp = float(row.get("predicted_sp") or 0) or None
        except (ValueError, TypeError):
            import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_results_sigma.py')
            pass
        horse_in_results = not str(row.get("reconciliation_provenance", "")).endswith("HORSE_ABSENT")

        if not pred_sp or pred_sp <= 1.0:
            if not horse_in_results:
                skip_reasons["non_runner"] += 1
                print(f"    skip [non_runner]: {row['predicted']} ({rid}) — not in result set")
            else:
                skip_reasons["no_sp"] += 1
                print(f"    skip [no_sp]: {row['predicted']} ({rid}) — sp_dec absent or ≤ 1.0")
            continue

        is_win = row["outcome"] == "WIN"
        pl = round(stake * (pred_sp - 1), 2) if is_win else round(-stake, 2)
        returns = round(stake * pred_sp, 2) if is_win else 0.0
        bankroll_before = round(current_bankroll, 2)
        bankroll_after = round(current_bankroll + pl, 2)
        current_bankroll = bankroll_after

        placed_at = vmeta.get("generated_at") or utc_now_iso()

        # confidence_level stores the verdict label as a numeric proxy:
        #   high → 1.0 | normal → 0.5 | low → 0.25
        # velo_prime_prob (raw win probability) is captured in reasoning.
        conf_label = (vmeta.get("confidence_level") or "low").lower()
        conf_numeric = {"high": 1.0, "normal": 0.5, "low": 0.25}.get(conf_label, 0.25)

        ledger_row = {
            "race_id": rid,
            "date": race_date,
            "course": row["course"],
            "race_time": _off_to_timestamp(race_date, row["off"]) if row.get("off") else placed_at,
            "horse": row["predicted"],
            "bet_type": tier,
            "stake": stake,
            "odds": pred_sp,
            "result": "WIN" if is_win else "LOSS",
            "returns": returns,
            "profit_loss": pl,
            "bankroll_before": bankroll_before,
            "bankroll_after": bankroll_after,
            "confidence_level": conf_numeric,
            "reasoning": f"velo_prime_v1 | tier={tier} | conf={conf_label} | prob={row['velo_prime_prob']:.4f} | outcome={row['outcome']} | sp={pred_sp}",
            "placed_at": placed_at,
            "settled_at": utc_now_iso(),
        }
        if sb_upsert("/betting_ledger", ledger_row, "race_id"):
            ledger_ok += 1
        else:
            skip_reasons["write_error"] += 1
            print(f"    skip [write_error]: {row['predicted']} ({rid})")

    print(f"  Ledger rows written: {ledger_ok}")
    for reason, count in skip_reasons.items():
        if count:
            print(f"    skip [{reason}]: {count}")

    # ── STEP 8: Telegram sigma report ─────────────────────────────────────────
    print("\nSTEP 8: Telegram sigma report")

    # A. Hits
    hit_lines = []
    for r in all_matched:
        if r["outcome"] == "WIN":
            hit_lines.append(f"  WIN  {r['course']:<18} {r['off']}  {r['predicted']} (prob={r['velo_prime_prob']:.4f})")

    # B. Notable misses (high prob but missed)
    notable_misses = sorted(
        [r for r in all_matched if r["outcome"] == "MISS" and r["velo_prime_prob"] >= 0.25],
        key=lambda r: -r["velo_prime_prob"],
    )

    # C. Frame picks (2nd/3rd)
    frame_lines = [r for r in all_matched if r["outcome"] == "PLACED"]

    _ew_tg_line = (
        f"EW picks:      {len(ew_rows)} placed {len(ew_placed)} ({ew_place_rate:.1%})\n"
        f"WIN picks:     {len(win_only_rows)} won {len(win_only_hits)} ({win_only_sr:.1%})\n"
    ) if (ew_rows or win_only_rows) else ""

    # Main sigma report
    sigma_msg = (
        f"VELO SIGMA REPORT — {_display_date}\n"
        f"{'=' * 35}\n"
        f"Races evaluated:  {total_matched}\n"
        f"Hits (1st):       {total_hits}  ({strike_rate:.1%})\n"
        f"Frames (top 3):   {total_hits + total_frames}  ({frame_rate:.1%})\n"
        f"Misses:           {total_misses}\n"
        + (f"Non-runners:      {total_nr} (excluded)\n" if total_nr else "")
        + f"\n"
        + _ew_tg_line
        + f"High-conf (>=0.30): {len(high_conf)} picks, {len(high_hits)} hits ({high_strike:.1%})\n"
        f"Avg prob (hits):    {avg_hit_prob:.4f}\n"
        f"Avg prob (misses):  {avg_miss_prob:.4f}\n"
        f"\n"
        f"SIGMA: {sigma_note}\n"
        f"Engine: velo_prime_v1 (SQPE v17 + specialists)"
    )
    tg(sigma_msg)
    print("  Sent: main sigma report")

    # Hits breakdown
    if hit_lines:
        tg("VELO WINS — " + _display_date + "\n" + "\n".join(hit_lines))
        print(f"  Sent: {len(hit_lines)} hits")

    # Miss class breakdown
    miss_breakdown = "\n".join([f"  {k}: {v}" for k, v in sorted(miss_classes.items(), key=lambda x: -x[1])])
    tg(
        f"VELO MISS ANALYSIS — {_display_date}\n"
        f"Miss classes:\n{miss_breakdown}\n"
        f"\nNotable fades (prob>=0.25 but missed):\n"
        + "\n".join(
            [
                f"  {r['course']} {r['off']}  {r['predicted']} (prob={r['velo_prime_prob']:.4f}) — won: {r['actual_name']}"
                for r in notable_misses[:5]
            ]
            or ["  none"]
        )
    )
    print(f"  Sent: miss analysis ({len(notable_misses)} notable fades)")

    # Frame picks
    if frame_lines:
        frame_msg = "VELO PLACED (2nd/3rd) — " + _display_date + "\n"
        frame_msg += "\n".join(
            [f"  {r['course']} {r['off']}  {r['predicted']} placed — won: {r['actual_name']}" for r in frame_lines[:10]]
        )
        tg(frame_msg)
        print(f"  Sent: {len(frame_lines)} frames")

    # Final report — status reflects sigma write truth
    sigma_status = "PASS" if sigma_ok > 0 else "FAIL"
    tg(
        f"VELO RESULTS COMPLETE — {_display_date}\n"
        f"Races: {total_matched}\n"
        f"Strike rate: {strike_rate:.1%}\n"
        f"Frame rate:  {frame_rate:.1%}\n"
        f"Ledger bets: {ledger_ok}  bankroll: £{current_bankroll:.2f}\n"
        f"Supabase: sigma_audits={sigma_ok}/{total_matched}  learned_patterns={patterns_saved}\n"
        f"Status: {sigma_status}"
    )
    print(f"  Sent: final report ({sigma_status})")

    # Hard fail if all sigma writes failed — this run produced no truth.
    # (A card where every matched race is a tier-X abstention has nothing to write
    # and is not a failure.)
    if sigma_ok == 0 and expected_audit_rows > 0:
        tg(
            f"VELO ALERT — SIGMA FAIL — {_display_date}\n"
            f"All {total_matched} sigma_audits writes failed.\n"
            f"Post-race truth not persisted. Investigate immediately."
        )
        print("\nFAIL — sigma_ok=0: no reconciliation truth persisted")
        _close_sigma_run(
            run_id, status="FAIL", error="ALL_SIGMA_WRITES_FAILED", races_processed=total_matched, results_processed=0
        )
        sys.exit(1)

    # ── STEP 9: Write local sigma artifact for Council / Mission Control ─────
    # This is a mirror artifact ONLY. sigma_audits truth is already in Supabase.
    # Purpose: let Council (SigmaCoverageAgent) read local JSON without DB query.
    print("\nSTEP 9: Write local sigma artifact")
    _sigma_dir = ROOT / "data" / "sigma_results"
    _sigma_dir.mkdir(parents=True, exist_ok=True)
    # Build per-race rows with VP provenance for downstream audit consumers.
    # VP is sourced from Supabase velo_verdicts (via `predictions` dict).
    # vp_source names the verdict artifact so backfill can trace exact provenance.
    _verdict_backup_name = f"velo_prime_verdicts_{race_date.replace('-', '_')}.json"
    _vp_rows = []
    for _row in all_matched:
        _rid = _row["race_id"]
        _pred_vpp = _row.get("velo_prime_prob")
        _vp_present = _pred_vpp is not None and _pred_vpp != 0
        _vp_rows.append(
            {
                "race_id": _rid,
                "course": _row.get("course", ""),
                "off": _row.get("off", ""),
                "predicted": _row.get("predicted", "?"),
                "actual_name": _row.get("actual_name", "?"),
                "winner_sp": _row.get("winner_sp", 0),
                "velo_prime_prob": _pred_vpp if _vp_present else None,
                "vp_source": "supabase_velo_verdicts" if _vp_present else None,
                "vp_provenance": "SUPABASE_VELO_VERDICTS" if _vp_present else "UNRECOVERABLE",
                "vp_recovered": False,
                "vp_missing_reason": None if _vp_present else "vp_not_in_supabase_verdict",
                "outcome": _row.get("outcome", ""),
                "miss_class": _row.get("miss_class", ""),
                "assigned_product": _row.get("assigned_product", "UNKNOWN"),
                "ew_outcome": _row.get("ew_outcome"),
            }
        )

    _sigma_artifact = {
        "date": race_date,
        "generated_at": utc_now_iso(),
        "expected_predictions": len(predictions),
        "result_races": len(results_by_id),
        "evaluated_count": total_matched,
        "wins": total_hits,
        "frames": total_frames,
        "misses": total_misses,
        "true_non_runners": total_nr,
        "true_non_runner_race_ids": sorted(non_runners),
        "official_non_results": total_non_results,
        "official_non_result_races": non_results,
        "identity_failures": 0,
        "no_result_count": no_result_ct,
        "total_reviewed": total_matched,
        "sr": round(strike_rate, 4),
        "frame_rate": round(frame_rate, 4),
        "miss_class_breakdown": miss_classes,
        "high_conf_n": len(high_conf),
        "high_conf_sr": round(high_strike, 4),
        "avg_hit_prob": round(avg_hit_prob, 4),
        "avg_miss_prob": round(avg_miss_prob, 4),
        "source": "sigma_reconciliation",
        "sigma_status": "PASS" if sigma_ok > 0 else "FAIL",
        "sigma_note": sigma_note,
        "learning_candidate_rows": sigma_ok,
        "unresolved_rows": no_result_ct,
        "raw_sigma_audits_preserved": True,
        "ew_tracking": {
            "ew_candidate_n": len(ew_rows),
            "ew_place_n": len(ew_placed),
            "ew_win_n": len(ew_won),
            "ew_place_rate": round(ew_place_rate, 4),
            "win_only_n": len(win_only_rows),
            "win_only_hits": len(win_only_hits),
            "win_only_sr": round(win_only_sr, 4),
        },
        "three_option_tracking": _load_three_option_summary(race_date),
        # Per-race rows with VP provenance — never omit, always write null + reason if unavailable.
        "rows": _vp_rows,
        "vp_coverage": {
            "total_rows": len(_vp_rows),
            "rows_with_vp": sum(1 for r in _vp_rows if r["velo_prime_prob"] is not None),
            "rows_missing_vp": sum(1 for r in _vp_rows if r["velo_prime_prob"] is None),
            "vp_source": "supabase_velo_verdicts",
        },
    }
    _dated_path = _sigma_dir / f"sigma_results_{race_date.replace('-', '_')}.json"
    _dated_path.write_text(json.dumps(_sigma_artifact, indent=2), encoding="utf-8")
    print(f"  Written: {_dated_path}")

    _md_lines = [
        f"# VELO Sigma Results — {race_date}",
        f"\n**Status:** {_sigma_artifact['sigma_status']} — {sigma_note}",
        f"\n| Metric | Value |",
        f"|---|---|",
        f"| Evaluated | {total_matched} |",
        f"| Wins | {total_hits} ({strike_rate:.1%}) |",
        f"| Frames | {total_frames} |",
        f"| Misses | {total_misses} |",
        f"| Non-runners excluded | {total_nr} |",
        f"| Official non-results | {total_non_results} |",
        f"| No-result | {no_result_ct} |",
        f"| High-conf (VP≥0.30) | {len(high_conf)} picks, {high_strike:.1%} SR |",
        f"| sigma_audits written | {sigma_ok}/{total_matched} |",
        f"\n**raw_sigma_audits_preserved:** true",
    ]
    (_sigma_dir / f"sigma_results_{race_date.replace('-', '_')}.md").write_text("\n".join(_md_lines), encoding="utf-8")

    # ── Summary ───────────────────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print(f"SIGMA COMPLETE — {race_date}")
    print(f"  Strike rate:  {strike_rate:.1%} ({total_hits}/{total_matched})")
    print(f"  Frame rate:   {frame_rate:.1%} ({total_hits + total_frames}/{total_matched})")
    print(f"  WIN_ONLY:     {len(win_only_rows)} picks  SR={win_only_sr:.1%} ({len(win_only_hits)} wins)")
    print(f"  EW_CANDIDATE: {len(ew_rows)} picks  place_rate={ew_place_rate:.1%} ({len(ew_placed)} placed, {len(ew_won)} won)")
    print(f"  Miss classes: {miss_classes}")
    print(f"  Sigma note:   {sigma_note}")
    print(
        f"  Supabase:     sigma_audits={sigma_ok}"
        + (f" (+{sigma_blocked_x} tier-X abstentions excluded)" if sigma_blocked_x else "")
        + f" learned_patterns={patterns_saved}"
    )
    _close_sigma_run(
        run_id, status="PASS", races_processed=total_matched, results_processed=sigma_ok,
        expected_rows=expected_audit_rows,
    )


if __name__ == "__main__":
    try:
        exit_code = main()
    except SystemExit:
        _close_sigma_run((os.getenv("_ACTIVE_SIGMA_RUN_ID") or "").strip() or None, status="FAIL", error="script exited before successful completion")
        raise
    except Exception as exc:
        _close_sigma_run((os.getenv("_ACTIVE_SIGMA_RUN_ID") or "").strip() or None, status="FAIL", error=str(exc))
        raise
    sys.exit(exit_code)
