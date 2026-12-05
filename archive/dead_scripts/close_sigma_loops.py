"""
VÉLØ — Sigma Loop Closer
========================
Pulls today's results from Racing API, reconciles against stored verdicts,
populates race_results / runner_results / velo_post_race_reviews / sigma_audits.

Single-run guard via pipeline_runs table — aborts if a run is already running (< 24h).
Stale running rows older than 24h are auto-closed as FAIL (age gate).

Run: python scripts/close_sigma_loops.py [--date YYYY-MM-DD]
"""

import os as _os
if not _os.environ.get('VELORIUM_ALLOW_SNAPSHOTS'):
    raise ImportError(
        f"Snapshot/archive file '{__file__}' was imported into a live Python process. "
        "This is a version-divergence hazard. If you need this file, copy it to scripts/ops/ first."
    )

import os
import sys
import json
import logging
import argparse
import uuid
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import hashlib
import requests
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv(Path(__file__).parent.parent / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] — %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("velo.sigma_closer")

# ─────────────────────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────────────────────
RACING_API_BASE = os.getenv("RACING_API_BASE_URL", "https://api.theracingapi.com").rstrip("/")
RACING_USER     = os.getenv("RACING_API_USERNAME", "")
RACING_PASS     = os.getenv("RACING_API_PASSWORD", "")
SUPA_URL        = os.getenv("SUPABASE_URL", "")
SUPA_KEY        = (os.getenv("SUPABASE_SERVICE_ROLE_KEY")
                   or os.getenv("SUPABASE_SERVICE_KEY")
                   or os.getenv("SUPABASE_KEY", ""))

RUN_TYPE = "results_reconciliation"

TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TG_CHAT  = os.getenv("TELEGRAM_CHAT_ID", "")


def tg(text: str) -> None:
    """Send a message to Telegram. Silent no-op if credentials missing."""
    if not TG_TOKEN or not TG_CHAT:
        return
    try:
        import urllib.request as _ur, json as _j
        body = _j.dumps({"chat_id": TG_CHAT, "text": text[:4096]}).encode()
        req = _ur.Request(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            data=body, headers={"Content-Type": "application/json"},
        )
        _ur.urlopen(req, timeout=10)
    except Exception as _e:
        log.warning("Telegram send failed: %s", _e)


# ─────────────────────────────────────────────────────────────
# Single-run guard
# ─────────────────────────────────────────────────────────────
def acquire_run_lock(db: Client, source_date: str) -> Optional[str]:
    """
    Insert a pipeline_runs row with run_state=running.
    Returns run_id if acquired, None if a recent run is already running (< 24h).
    Running rows older than 24h are closed as FAIL (age gate) and a new row is inserted.
    """
    SERVICE = "velo_sigma_closer"
    AGE_GATE_HOURS = 24
    now = datetime.now(timezone.utc)
    existing_run_id = (os.getenv("PIPELINE_RUN_ID") or "").strip()

    if existing_run_id:
        log.info("Using pre-claimed pipeline run from trigger: %s", existing_run_id)
        return existing_run_id

    existing = (
        db.table("pipeline_runs")
        .select("id, started_at")
        .eq("service_name", SERVICE)
        .eq("source_date", source_date)
        .eq("run_state", "running")
        .execute()
    )

    for row in (existing.data or []):
        try:
            started_raw = row["started_at"]
            started = datetime.fromisoformat(started_raw.rstrip("Z")).replace(tzinfo=timezone.utc)
        except Exception:
            started = now - timedelta(hours=AGE_GATE_HOURS + 1)  # treat as stale

        age_hours = (now - started).total_seconds() / 3600
        if age_hours >= AGE_GATE_HOURS:
            # Stale — close as FAIL and allow new run
            db.table("pipeline_runs").update({
                "run_state":     "completed",
                "status":        "FAIL",
                "finished_at":   now.isoformat(),
                "error_message": f"Closed by age gate ({age_hours:.1f}h stale): superseded by new run",
            }).eq("id", row["id"]).execute()
            log.warning(
                "STALE_LOCK: age gate closed run %s (%.1fh old). "
                "This may indicate a zombie container or perpetually hanging process. "
                "Investigate if this recurs.",
                row["id"], age_hours,
            )
            tg(
                f"VELO SIGMA ALERT\n"
                f"Stale lock override: run {row['id'][:8]}... was {age_hours:.1f}h old.\n"
                f"Auto-closed as FAIL. New run starting.\n"
                f"If this recurs, investigate zombie processes."
            )
        else:
            log.warning(
                "Run already running (id=%s, age=%.1fh). Aborting.",
                row["id"], age_hours,
            )
            return None

    run_id = str(uuid.uuid4())
    db.table("pipeline_runs").insert({
        "id":             run_id,
        "service_name":   SERVICE,
        "run_type":       RUN_TYPE,
        "started_at":     now.isoformat(),
        "run_state":      "running",
        "trigger_source": os.getenv("TRIGGER_SOURCE", "manual") or "manual",
        "source_date":    source_date,
        "environment":    os.getenv("RAILWAY_ENVIRONMENT", "production"),
    }).execute()
    log.info("Run lock acquired: %s", run_id)
    return run_id


def release_run_lock(
    db: Client,
    run_id: str,
    status: str,
    races: int = 0,
    runners: int = 0,
    results: int = 0,
    error: Optional[str] = None,
) -> None:
    db.table("pipeline_runs").update({
        "run_state":        "completed",
        "finished_at":      datetime.now(timezone.utc).isoformat(),
        "status":           status,
        "races_processed":  races,
        "runners_processed": runners,
        "results_processed": results,
        "error_message":    error,
    }).eq("id", run_id).execute()
    log.info("Run lock released: %s → %s", run_id, status)


# ─────────────────────────────────────────────────────────────
# Racing API fetch
# ─────────────────────────────────────────────────────────────
def fetch_results(target_date: str) -> List[Dict]:
    """
    Fetch results from Racing API.

    Same-day:  GET /v1/results/today          (Basic+ plan)
    Past-date: GET /v1/results?start_date=&end_date=  (Standard+ plan)

    NOTE: the historical endpoint uses start_date / end_date — NOT a bare
    'date' parameter. Sending 'date=' returns 422 Unprocessable Entity.
    """
    if not RACING_USER or not RACING_PASS:
        raise EnvironmentError("RACING_API_USERNAME / RACING_API_PASSWORD not set")

    session = requests.Session()
    session.auth = (RACING_USER, RACING_PASS)
    session.headers["Accept"] = "application/json"

    today = str(date.today())
    # Strip any trailing /v1 from base to avoid double-pathing
    base = RACING_API_BASE.rstrip("/").removesuffix("/v1")
    if target_date == today:
        url = f"{base}/v1/results/today"
        params = {}
    else:
        # Historical endpoint — requires Standard plan.
        # Correct params: start_date + end_date (not 'date').
        url = f"{base}/v1/results"
        params = {"start_date": target_date, "end_date": target_date}

    log.info("GET %s %s", url, params or "")
    resp = session.get(url, params=params, timeout=30)

    if resp.status_code == 402:
        log.error(
            "Racing API 402 — subscription does not include results. "
            "Upgrade to Standard/Pro plan. Marking run partial."
        )
        return []
    if resp.status_code == 403:
        log.error(
            "Racing API 403 — historical results (/v1/results) require Standard plan. "
            "Same-day cron (/v1/results/today) requires Basic. "
            "Current plan does not cover past-date rerun for %s. Marking run partial.",
            target_date,
        )
        return []
    if resp.status_code == 404:
        log.warning("No results found for %s (404)", target_date)
        return []
    if resp.status_code == 422:
        log.error(
            "Racing API 422 — unprocessable request for %s. "
            "Check endpoint params. URL: %s params: %s",
            target_date, resp.url, params,
        )
        return []

    resp.raise_for_status()
    data = resp.json()

    # API returns either a list or {"results": [...]}
    if isinstance(data, list):
        return data
    return data.get("results", [])


# ─────────────────────────────────────────────────────────────
# Insert race_results + runner_results
# ─────────────────────────────────────────────────────────────
def store_race_result(db: Client, race_id: str, api_result: Dict) -> int:
    """
    Upsert one race into race_results.
    Returns count of runner_results inserted.
    """
    now = datetime.now(timezone.utc).isoformat()

    # race_results row
    race_row = {
        "race_id": race_id,
        "winning_time_detail": api_result.get("winning_time"),
        "tote_win": _safe_float(api_result.get("tote_win")),
        "tote_place": api_result.get("tote_place"),       # jsonb
        "tote_exacta": _safe_float(api_result.get("tote_exacta")),
        "tote_csf": _safe_float(api_result.get("tote_csf")),
        "tote_trifecta": _safe_float(api_result.get("tote_trifecta")),
        "tote_tricast": _safe_float(api_result.get("tote_tricast")),
        "non_runners": api_result.get("non_runners", []),
        "reconciled_at": now,
    }
    db.table("race_results").upsert(race_row, on_conflict="race_id").execute()

    # runner_results rows
    runners = api_result.get("runners", [])
    count = 0
    for r in runners:
        horse_id = r.get("horse_id") or r.get("id", "")
        if not horse_id:
            continue
        position = _safe_int(r.get("position"))
        row = {
            "race_id": race_id,
            "horse_id": horse_id,
            "position": position,
            "position_text": str(r.get("position", "")),
            "sp": str(r.get("sp", "")),
            "sp_dec": _safe_float(r.get("sp_dec") or r.get("sp")),
            "bsp": _safe_float(r.get("bsp")),
            "btn": _safe_float(r.get("btn")),
            "ovr_btn": _safe_float(r.get("ovr_btn")),
            "time": r.get("time", ""),
            "prize": _safe_float(r.get("prize")),
            "in_running_comment": r.get("in_running_comment", ""),
            "is_winner": (position == 1),
        }
        db.table("runner_results").upsert(
            row, on_conflict="race_id,horse_id"
        ).execute()
        count += 1

    log.info("  race %s → %d runner_results stored", race_id, count)
    return count


# ─────────────────────────────────────────────────────────────
# Signal attribution — forensic miss analysis
# ─────────────────────────────────────────────────────────────
_SPECIALIST_SIGNALS = [
    "improvement_score",
    "market_deception_score",
    "place_prob",
    "longshot_prob",
    "release_day_prob",
    "draw_bias_score",
    "comment_intel_score",
]
_ATTRIBUTION_THRESHOLD = 0.05  # winner must lead by this margin to count


def _attribute_miss_signals(
    full_analysis: list,
    top_pick_id: str,
    winner_id: str,
) -> dict:
    """
    Compare specialist signal scores between winner and top_pick.
    Returns dict with:
      top_pick_scores, winner_scores,
      winner_dominated_signals {signal: delta},
      primary_miss_signal (signal winner dominated most)
    Returns {} if data is absent or winner == top_pick.
    """
    if not full_analysis or not winner_id or winner_id == top_pick_id:
        return {}

    top_scores: dict = {}
    winner_scores: dict = {}

    for runner in full_analysis:
        if isinstance(runner, str):
            try:
                runner = json.loads(runner)
            except Exception:
                continue
        if not isinstance(runner, dict):
            continue
        rid = runner.get("horse_id") or runner.get("horse", "")
        if rid == top_pick_id:
            for s in _SPECIALIST_SIGNALS:
                v = runner.get(s)