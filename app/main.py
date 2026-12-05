"""
VÉLØ Oracle - FastAPI Main Application
Production-ready with CORS, health checks, and API routing
"""

import asyncio
import hmac
import json
import logging
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.runtime_env import resolve_supabase_service_key, resolve_supabase_url, utc_now, utc_now_iso

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
ROOT = pathlib.Path(__file__).resolve().parents[1]


_sentient_state: dict | None = None

_SOFT_SCHEMA_RUNTIME_NAMES = {"local", "dev", "development", "test", "testing"}
_TRIGGER_AGE_GATE_HOURS = 24
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_TARGET_DATE_LEN = 10
_PIPELINE_TRIGGER_SOURCES = {"manual", "github_actions_scheduled", "github_actions_manual", "api_manual"}
_TRIGGER_SERVICE_CONFIG = {
    "score_daily": {
        "service_name": "velo-prime-scoring",
        "run_type": "daily_scoring",
    },
    "sigma": {
        "service_name": "velo-results-sigma",
        "run_type": "results_reconciliation_light",
    },
    "sigma_daily": {
        "service_name": "velo_sigma_closer",
        "run_type": "results_reconciliation",
    },
}


def _secrets_match(provided: str | None, expected: str | None) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided, expected)


def _validate_target_date_or_empty(target_date: str | None) -> str:
    raw = (target_date or "").strip()
    if not raw:
        return ""
    if len(raw) > _MAX_TARGET_DATE_LEN:
        raise HTTPException(status_code=400, detail="target_date too long; expected YYYY-MM-DD")
    if not _DATE_RE.fullmatch(raw):
        raise HTTPException(status_code=400, detail="Invalid target_date; expected YYYY-MM-DD")
    return raw


def _normalize_pipeline_trigger_source(trigger_source: str) -> str:
    """Map arbitrary ingress labels onto the live pipeline_runs enum surface."""
    raw = (trigger_source or "").strip()
    if raw in _PIPELINE_TRIGGER_SOURCES:
        return raw
    if raw.startswith("github_actions"):
        return "github_actions_scheduled" if "scheduled" in raw else "github_actions_manual"
    logger.warning(
        "Unknown trigger_source '%s' normalized to api_manual for pipeline_runs compatibility",
        raw or "<empty>",
    )
    return "api_manual"


def _spawn_trigger_subprocess(
    *,
    script_path: pathlib.Path,
    trigger_source: str,
    target_date: str,
    service_name: str,
    run_id: str | None = None,
) -> tuple[subprocess.Popen, pathlib.Path]:
    target_date = _validate_target_date_or_empty(target_date)
    env = os.environ.copy()
    env["TRIGGER_SOURCE"] = trigger_source
    if run_id:
        env["PIPELINE_RUN_ID"] = run_id
        env["PIPELINE_SERVICE_NAME"] = service_name

    cmd = [sys.executable, str(script_path)]
    if target_date:
        cmd += ["--date", target_date]

    log_dir = pathlib.Path(__file__).parent.parent / "logs" / "triggers"
    log_dir.mkdir(parents=True, exist_ok=True)
    safe_target = target_date or "today"
    timestamp = utc_now().strftime("%Y%m%dT%H%M%SZ")
    log_path = log_dir / f"{service_name}_{safe_target}_{timestamp}.log"
    log_handle = log_path.open("ab")
    try:
        proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=str(script_path.parent.parent),
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
    finally:
        log_handle.close()
    return proc, log_path


def _schema_verification_mode() -> str:
    runtime = (
        settings.API_ENV or os.getenv("API_ENV") or os.getenv("ENV") or os.getenv("RAILWAY_ENVIRONMENT") or "local"
    ).lower()
    if runtime in _SOFT_SCHEMA_RUNTIME_NAMES:
        return "soft"
    return "strict"


def _pipeline_run_api_config() -> tuple[str, str]:
    sb_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    sb_key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY", "") or os.getenv("SUPABASE_KEY", "")
    )
    return sb_url, sb_key


def _pipeline_request(method: str, path: str, *, data: dict | None = None) -> tuple[int, bytes]:
    sb_url, sb_key = _pipeline_run_api_config()
    if not sb_url or not sb_key:
        return 0, b"missing Supabase credentials"

    body = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(
        f"{sb_url}/rest/v1/{path}",
        data=body,
        method=method,
        headers={
            "apikey": sb_key,
            "Authorization": f"Bearer {sb_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""
    except Exception as exc:  # pragma: no cover
        logger.warning("Swallowed exception in _pipeline_request: %s", exc, exc_info=True)
        return 0, str(exc).encode()


def _parse_pipeline_rows(payload: bytes) -> list[dict]:
    if not payload:
        return []
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except Exception as exc:
        logger.warning("Swallowed exception in _parse_pipeline_rows: %s", exc, exc_info=True)
        return []
    return parsed if isinstance(parsed, list) else []


def _parse_iso_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception as exc:
        logger.warning("Swallowed exception in _parse_iso_utc: %s", exc, exc_info=True)
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _patch_pipeline_run(run_id: str, patch: dict) -> None:
    status, body = _pipeline_request("PATCH", f"pipeline_runs?id=eq.{run_id}", data=patch)
    if status not in (200, 204):
        raise RuntimeError(f"pipeline_runs patch failed HTTP {status}: {body.decode(errors='replace')[:200]}")


def _write_reject_event(
    *,
    service_name: str,
    source_date: str,
    existing_run_id: str,
    trigger_source: str,
    rejection_reason: str,
) -> None:
    """Durably record a rejected duplicate trigger in trigger_reject_events."""
    row = {
        "event_type": "duplicate_trigger_rejected",
        "service_name": service_name,
        "source_date": source_date,
        "existing_run_id": existing_run_id,
        "incoming_trigger_source": trigger_source,
        "normalized_trigger_source": trigger_source or "unknown",
        "rejection_reason": rejection_reason,
    }
    try:
        status, body = _pipeline_request("POST", "trigger_reject_events", data=row)
        if status not in (200, 201):
            logger.warning(
                "trigger_reject_events write failed HTTP %s for %s/%s: %s",
                status,
                service_name,
                source_date,
                body.decode(errors="replace")[:200],
            )
        else:
            logger.info(
                "trigger_reject_events: recorded duplicate reject for %s/%s run=%s",
                service_name,
                source_date,
                existing_run_id,
            )
    except Exception as exc:
        logger.warning("trigger_reject_events write raised: %s", exc)


def _claim_trigger_run(*, service_name: str, run_type: str, source_date: str, trigger_source: str) -> dict:
    sb_url, sb_key = _pipeline_run_api_config()
    if not sb_url or not sb_key:
        raise HTTPException(status_code=503, detail="Trigger requires durable pipeline_runs access")

    now = utc_now()
    normalized_trigger_source = _normalize_pipeline_trigger_source(trigger_source)
    status, body = _pipeline_request(
        "GET",
        (
            f"pipeline_runs?select=id,started_at,run_state,status"
            f"&service_name=eq.{service_name}&source_date=eq.{source_date}&run_state=eq.running"
            f"&order=started_at.desc&limit=5"
        ),
    )
    if status not in (200, 206):
        raise HTTPException(status_code=503, detail="Unable to verify trigger admission state")

    for row in _parse_pipeline_rows(body):
        started = _parse_iso_utc(row.get("started_at"))
        age_hours = (now - started).total_seconds() / 3600 if started is not None else (_TRIGGER_AGE_GATE_HOURS + 1)
        if age_hours >= _TRIGGER_AGE_GATE_HOURS:
            _patch_pipeline_run(
                row["id"],
                {
                    "run_state": "completed",
                    "status": "FAIL",
                    "finished_at": now.isoformat().replace("+00:00", "Z"),
                    "error_message": f"Closed by trigger age gate ({age_hours:.1f}h stale): superseded by new trigger",
                },
            )
            logger.warning("Trigger age-gate closed stale run %s for %s/%s", row["id"], service_name, source_date)
        else:
            _write_reject_event(
                service_name=service_name,
                source_date=source_date,
                existing_run_id=row["id"],
                trigger_source=normalized_trigger_source,
                rejection_reason=f"run_already_running (age={age_hours:.1f}h)",
            )
            return {
                "status": "duplicate",
                "run_id": row["id"],
                "detail": f"run already running (age={age_hours:.1f}h)",
            }

    run_id = str(uuid.uuid4())
    insert_row = {
        "id": run_id,
        "service_name": service_name,
        "run_type": run_type,
        "source_date": source_date,
        "run_state": "running",
        # Terminal truth only. In-flight rows must keep status NULL until close.
        "status": None,
        "trigger_source": normalized_trigger_source,
        "started_at": now.isoformat().replace("+00:00", "Z"),
        "environment": os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("ENV") or os.getenv("API_ENV") or "production",
        "error_message": None,
    }
    status, body = _pipeline_request("POST", "pipeline_runs", data=insert_row)
    if status in (200, 201):
        return {"status": "created", "run_id": run_id}
    if status in (400, 409):
        dup_status, dup_body = _pipeline_request(
            "GET",
            (
                f"pipeline_runs?select=id,started_at,run_state,status"
                f"&service_name=eq.{service_name}&source_date=eq.{source_date}&run_state=eq.running"
                f"&order=started_at.desc&limit=1"
            ),
        )
        dup_rows = _parse_pipeline_rows(dup_body) if dup_status in (200, 206) else []
        if dup_rows:
            _write_reject_event(
                service_name=service_name,
                source_date=source_date,
                existing_run_id=dup_rows[0]["id"],
                trigger_source=normalized_trigger_source,
                rejection_reason="run_already_running (race condition on insert)",
            )
            return {"status": "duplicate", "run_id": dup_rows[0]["id"], "detail": "run already running"}
    raise HTTPException(status_code=503, detail=f"Unable to claim durable trigger run: HTTP {status}")


# ── Fix 1.2: Schema verification ─────────────────────────────────────────────


async def _verify_schema_at_startup() -> None:
    """
    Fail fast if required tables or columns are absent in Supabase.

    Fatal (raises RuntimeError):
      • race_truth_audits table missing  — truth loop cannot write

    Non-fatal (warning only):
      • shadow_verdicts table missing    — shadow lab optional

    Fatal (raises RuntimeError) if velo_verdicts is reachable but required
    columns are absent:
      • active_components, t