import os as _os
if not _os.environ.get('VELORIUM_ALLOW_SNAPSHOTS'):
    raise ImportError(
        f"Snapshot/archive file '{__file__}' was imported into a live Python process. "
        "This is a version-divergence hazard. If you need this file, copy it to scripts/ops/ first."
    )

def _norm_course(value: str) -> str:
    """Canonical normalized course name."""
    import re as _re
    v = str(value or "").strip().lower()
    v = v.replace("(aw)", "").replace("aw", "").strip()
    return _re.sub(r"[^a-z]", "", v)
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
import json
import os
import sys
import urllib.request
import urllib.error
import uuid
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))

from app.core.runtime_env import load_optional_env_file, utc_now_iso  # noqa: E402

load_optional_env_file(ROOT / ".env")

from src.constants import (  # noqa: E402
    validate_outcome,
    validate_tier,
)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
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


def _candidate_bst_times(off_time: str) -> list[str]:
    """Generate ±3-minute candidate BST time strings (HH.MM) for course-time fallback matching."""
    try:
        h, m = map(int, off_time.replace(":", ".").split("."))
        total = h * 60 + m
        cands = []
        for delta in range(-3, 4):
            t = total + delta
            cands.append(f"{t // 60:02d}.{t % 60:02d}")
        return cands
    except Exception:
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


def _open_sigma_run(source_date: str) -> str | None:
    existing_run_id = (os.getenv("PIPELINE_RUN_ID") or "").strip()
    if existing_run_id:
        return existing_run_id
    if not SB_URL or not SB_KEY:
        return None
    run_id = str(uuid.uuid4())
    status, _body = _pipeline_request(
        "POST",
        "/pipeline_runs",
        {
            "id": run_id,
            "service_name": SIGMA_SERVICE,
            "run_type": SIGMA_RUN_TYPE,
            "source_date": source_date,
            "run_state": "running",
            "status": "TRIGGERED",
            "trigger_source": os.getenv("TRIGGER_SOURCE", "manual") or "manual",
            "started_at": utc_now_iso(),
            "environment": os.getenv("RAILWAY_ENVIRONMENT", "production"),
        },
    )
    return run_id if status in (200, 201) else None


def _close_sigma_run(run_id: str | None, *, status: str, error: str | None = None) -> None:
    if not run_id or not SB_URL or not SB_KEY:
        return
    patch = {
        "run_state": "completed",
        "status": status,
        "finished_at": utc_now_iso(),
    }
    if error:
        patch["error_message"] = error[:500]
    _pipeline_request("PATCH", f"/pipeline_runs?id=eq.{run_id}", patch)


# ── helpers ──────────────────────────────────────────────────────────────────


def tg(text: str) -> bool:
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