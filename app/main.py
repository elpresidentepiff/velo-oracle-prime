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
      • active_components, top_horse_readiness_state,
        race_archetype, g_shadow_multiplier

    Non-fatal (warning only):
      • Supabase env vars missing        — misconfiguration, not schema gap
      • Supabase unreachable             — infra issue, not schema gap
    """
    import urllib.error
    import urllib.request

    sb_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    sb_key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY", "") or os.getenv("SUPABASE_KEY", "")
    )

    mode = _schema_verification_mode()
    if not sb_url or not sb_key:
        message = "[startup:schema] SUPABASE_URL or Supabase service key not set"
        if mode == "strict":
            raise RuntimeError(f"{message} — refusing startup because schema truth cannot be verified in live runtime")
        logger.warning("%s — skipping schema verification in soft runtime", message)
        return

    def _sb_get(path: str) -> tuple[int, bytes]:
        """Return (status_code, body) for a Supabase REST GET. Never raises."""
        try:
            req = urllib.request.Request(
                f"{sb_url}/rest/v1/{path}",
                headers={
                    "apikey": sb_key,
                    "Authorization": f"Bearer {sb_key}",
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read() or b""
        except Exception as exc:
            return 0, str(exc).encode()

    errors: list[str] = []

    # ── 1. Required tables (fatal if missing) ─────────────────────────────────
    for table in ("race_truth_audits",):
        status, body = _sb_get(f"{table}?select=id&limit=0")
        if status == 200:
            logger.info("[startup:schema] table %s — PRESENT", table)
        elif status == 0:
            detail = body.decode(errors="replace")
            if mode == "strict":
                errors.append(
                    f"Cannot verify required table '{table}' because Supabase was unreachable: {detail[:200]}"
                )
            else:
                logger.warning(
                    "[startup:schema] Could not reach Supabase to check %s: %s — proceeding in soft runtime",
                    table,
                    detail,
                )
        else:
            msg = body.decode(errors="replace")
            errors.append(f"Required table '{table}' is missing or inaccessible (HTTP {status}): {msg[:200]}")
            logger.error("[startup:schema] MISSING table %s — %s", table, msg[:200])

    # ── 1b. Optional tables (non-fatal if missing) ────────────────────────────
    for table in ("shadow_verdicts",):
        status, body = _sb_get(f"{table}?select=id&limit=0")
        if status == 200:
            logger.info("[startup:schema] optional table %s — PRESENT", table)
        elif status == 0:
            logger.warning(
                "[startup:schema] Could not reach Supabase to check optional table %s: %s",
                table,
                body.decode(errors="replace")[:200],
            )
        else:
            logger.warning(
                "[startup:schema] optional table %s missing or inaccessible (non-fatal) — %s",
                table,
                body.decode(errors="replace")[:200],
            )

    # ── 2. Required columns in velo_verdicts ──────────────────────────────────
    REQUIRED_COLS = "active_components,top_horse_readiness_state,race_archetype,g_shadow_multiplier"
    status, body = _sb_get(f"velo_verdicts?select={REQUIRED_COLS}&limit=1")
    if status == 200:
        logger.info("[startup:schema] velo_verdicts required columns — PRESENT")
    elif status == 0:
        if mode == "strict":
            errors.append(
                f"Cannot verify velo_verdicts required columns because Supabase was unreachable: {body.decode(errors='replace')[:300]}"
            )
        else:
            logger.warning(
                "[startup:schema] Could not reach Supabase to check velo_verdicts columns — proceeding in soft runtime"
            )
    else:
        msg = body.decode(errors="replace")
        # 404 = table missing entirely; 400 = column missing (PostgREST returns details)
        errors.append(
            f"velo_verdicts column check failed (HTTP {status}) — "
            f"run migration to add: {REQUIRED_COLS}. Detail: {msg[:300]}"
        )
        logger.error(
            "[startup:schema] velo_verdicts column check FAILED HTTP %d — %s",
            status,
            msg[:300],
        )

    if errors:
        raise RuntimeError(
            "[startup] Schema verification failed — fix before deploying:\n" + "\n".join(f"  • {e}" for e in errors)
        )

    logger.info("[startup:schema] All required tables and columns verified OK")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load models once at startup, release on shutdown."""
    global _sentient_state

    # ── Fix 1.1: G Shadow mode guard ─────────────────────────────────────────
    # Refuse startup if G shadow is not in safe shadow mode.
    # To promote G to live: VELO_G_SHADOW_MODE=live AND remove this assertion.
    _g_mode = os.getenv("VELO_G_SHADOW_MODE", "shadow").lower()
    if _g_mode == "live":
        raise RuntimeError(
            "[startup] BLOCKED: VELO_G_SHADOW_MODE=live — G shadow multiplier "
            "would apply to all velo_prime_prob values. This is not approved for "
            "live control. Set VELO_G_SHADOW_MODE=shadow to proceed."
        )
    logger.info("[startup] G shadow mode: %s (safe)", _g_mode)

    # ── Phase 1: Truth Reconciliation Path Guards ─────────────────────────────
    _root = pathlib.Path(__file__).parent.parent
    _canonical_paths = {
        "score_daily": _root / "app" / "pipelines" / "score_daily_runner.py",
        "sigma": _root / "app" / "pipelines" / "sigma_runner.py",
        "ingest": _root / "app" / "pipelines" / "results_ingest_runner.py",
    }
    _missing = [name for name, p in _canonical_paths.items() if not p.exists()]
    if _missing:
        raise RuntimeError(f"[startup] BLOCKED: Missing canonical pipeline wrappers: {', '.join(_missing)}")

    # ── Batch 3: Safety Enforcement & Import Guards ──────────────────────────
    from app.core.safety_guards import run_safety_scan

    if not run_safety_scan():
        raise RuntimeError("[startup] BLOCKED: Safety violation detected in live path (forbidden imports)")

    # Strict Mode Assertions
    _exec_mode = os.getenv("VELO_EXECUTION_MODE", "PAPER").upper()
    _bf_mode = os.getenv("BETFAIR_MODE", "PAPER").upper()

    if _exec_mode == "LIVE":
        raise RuntimeError("[startup] BLOCKED: VELO_EXECUTION_MODE=LIVE is forbidden in this environment.")
    if _bf_mode == "LIVE":
        raise RuntimeError("[startup] BLOCKED: BETFAIR_MODE=LIVE is forbidden in this environment.")

    logger.info(
        "[startup] Truth Fingerprint: SCORE=%s SIGMA=%s G_MODE=%s EXEC_MODE=%s BF_MODE=%s",
        "score_daily_runner.py",
        "sigma_runner.py",
        _g_mode,
        _exec_mode,
        _bf_mode,
    )

    # ── Fix 1.2: Migration / schema verification ──────────────────────────────
    # Fail fast if required columns or tables are absent.
    # Missing columns → truth loop writes incomplete rows → learning corrupted.
    await _verify_schema_at_startup()

    logger.info("Models load deferred to runtime or handled by sqpe_v17_service")

    # Sentient bridge — Phase 1 (audit only, no scoring change)
    try:
        from app.playbooks.playbook_g_sentient_loopback import SentientLoopbackEngine

        _g = SentientLoopbackEngine()
        _raw = _g.get_evolutionary_state()
        _source = "disk" if _raw.get("total_races_observed", 0) > 0 else "unknown"
        _sentient_state = {**_raw, "_source": _source}
        logger.info(
            "[sentient] G state loaded at startup — source=%s races_observed=%d aggression=%.3f",
            _source,
            _raw.get("total_races_observed", 0),
            _raw.get("appetite_state", {}).get("aggression_level", -1.0),
        )
    except Exception as e:
        _sentient_state = None
        logger.warning("[sentient] G state load failed at startup (non-fatal): %s", e)

    # ── Security hardening validator ─────────────────────────────────────────
    # Permanent guard against DB security regression.
    # Runs on every startup. Logs CRITICAL if hardening has been lost.
    # Non-fatal: app continues to run but operator is alerted immediately.
    # If regression is detected, run: scripts/migrations/002_full_security_hardening.sql
    try:
        from app.services.security_validator import run_security_check

        _sec = run_security_check()
        if _sec.get("status") == "failed":
            logger.critical(
                "[startup] ❌ SECURITY REGRESSION DETECTED — "
                "Run scripts/migrations/002_full_security_hardening.sql immediately. "
                "tables_rls_disabled=%d views_not_invoker=%d "
                "functions_mutable_search_path=%d matviews_exposed=%d",
                _sec.get("tables_rls_disabled", -1),
                _sec.get("views_not_invoker", -1),
                _sec.get("functions_mutable_search_path", -1),
                _sec.get("matviews_exposed", -1),
            )
        elif _sec.get("status") == "partial":
            logger.warning(
                "[startup] SECURITY VALIDATION PARTIAL — checked=%s unchecked=%s detail=%s",
                _sec.get("checked_objects"),
                _sec.get("unchecked_objects"),
                _sec.get("error_detail"),
            )
        elif _sec.get("status") == "skipped":
            logger.info(
                "[startup] Security check skipped — %s",
                _sec.get("error_detail"),
            )
        elif not _sec.get("verified"):
            logger.critical(
                "[startup] SECURITY VERIFICATION INCOMPLETE - "
                "database hardening could not be verified. "
                "status=%s error_code=%s detail=%s",
                _sec.get("status"),
                _sec.get("error_code"),
                _sec.get("error_detail"),
            )
    except Exception as _sec_err:
        logger.warning("[startup] Security validator failed to load (non-fatal): %s", _sec_err)

    # Register Telegram webhook so velo_agent_bot can receive messages
    _register_webhook()

    yield
    logger.info("VÉLØ Oracle API shutting down")


# Create FastAPI app
app = FastAPI(
    title="VÉLØ Oracle API",
    version="v1.0",
    description="Production horse racing prediction engine",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS Middleware - CRITICAL for Cloudflare Worker
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],  # Allow all methods (GET, POST, OPTIONS, etc.)
    allow_headers=["*"],  # Allow all headers
)

# Import and include routers
try:
    from app.routers.features import router as features_router
    from app.routers.monitoring import router as monitoring_router

    app.include_router(features_router, prefix="/features", tags=["features"])
    app.include_router(monitoring_router, prefix="/monitoring", tags=["monitoring"])
    logger.info("✅ Feast Feature Store and Evidently Monitoring routers loaded")
except ImportError as e:
    logger.warning(f"⚠️  Feature/Monitoring routers not available: {e}")

# Static files — Governed Card Dashboard
_STATIC_DIR = pathlib.Path(__file__).parent / "static"
if _STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

# Environment
ENV = settings.API_ENV
API_KEY = os.getenv("API_KEY", "")


# API Key validation
async def verify_api_key(x_api_key: str = Header(None)):
    """Verify API key from header"""
    if not API_KEY:
        # API_KEY env var not set — refuse all requests rather than silently bypass
        logger.warning("API_KEY not configured — rejecting request")
        raise HTTPException(status_code=503, detail="API key not configured on this server")

    if not _secrets_match(x_api_key, API_KEY):
        raise HTTPException(status_code=403, detail="Invalid API key")

    return True


# Health check endpoint - CRITICAL for Railway
@app.get("/health")
async def health_check():
    """
    Real health check — fails if DB unreachable or last scoring run is stale.
    Returns HTTP 503 on any critical failure so Railway detects the problem.
    """
    import json as _json
    import os as _os
    import urllib.error
    import urllib.request

    issues = []
    details: dict = {
        "app": "VÉLØ Oracle",
        "version": "v1.0",
        "environment": ENV,
        "timestamp": utc_now_iso(),
    }

    # ── 1. Supabase reachability ──────────────────────────────────────────────
    sb_url = _os.getenv("SUPABASE_URL", "")
    sb_key = (
        _os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or _os.getenv("SUPABASE_SERVICE_KEY", "")
        or _os.getenv("SUPABASE_KEY", "")
    )
    if not sb_url or not sb_key:
        issues.append("SUPABASE_URL or Supabase service key env vars missing")
        details["db"] = "UNCONFIGURED"
    else:
        try:
            req = urllib.request.Request(
                f"{sb_url}/rest/v1/pipeline_runs?select=id&limit=1",
                headers={
                    "apikey": sb_key,
                    "Authorization": f"Bearer {sb_key}",
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=5):
                details["db"] = "REACHABLE"
        except Exception as e:
            issues.append(f"Supabase unreachable: {e}")
            details["db"] = "UNREACHABLE"

    # ── 2. Last successful scoring run freshness (must be < 26 hours ago) ────
    STALE_HOURS = 26
    if sb_url and sb_key and "UNREACHABLE" not in details.get("db", ""):
        try:
            req = urllib.request.Request(
                f"{sb_url}/rest/v1/pipeline_runs?select=started_at,status&status=eq.PASS&order=started_at.desc&limit=1",
                headers={
                    "apikey": sb_key,
                    "Authorization": f"Bearer {sb_key}",
                    "Accept": "application/json",
                    "Prefer": "",
                },
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                rows = _json.loads(r.read())
            if not rows:
                issues.append("No PASS pipeline_run found — scoring may never have run successfully")
                details["last_scoring_run"] = "NEVER"
            else:
                last_ts_str = rows[0].get("started_at", "")
                if last_ts_str:
                    # Accept ISO strings with or without trailing Z
                    # Strip timezone info to compare as naive UTC
                    last_ts = datetime.fromisoformat(last_ts_str.rstrip("Z"))
                    if last_ts.tzinfo is None:
                        last_ts = last_ts.replace(tzinfo=UTC)
                    age_hours = (utc_now() - last_ts).total_seconds() / 3600
                    details["last_scoring_run"] = f"{age_hours:.1f}h ago"
                    if age_hours > STALE_HOURS:
                        issues.append(f"Last PASS scoring run is {age_hours:.1f}h ago (threshold: {STALE_HOURS}h)")
                        details["last_scoring_run_status"] = "STALE"
                    else:
                        details["last_scoring_run_status"] = "FRESH"
        except Exception as e:
            issues.append(f"Could not check last scoring run: {e}")
            details["last_scoring_run"] = "UNKNOWN"

    # ── 3. Model artifact present and loadable ───────────────────────────────
    # Mirrors model_manager.load_sqpe() exactly: sqpe_v17 first, sqpe_v16 fallback.
    # File existence is not enough — a corrupt pickle must also fail this check.
    import pathlib as _pathlib

    import joblib as _joblib

    _model_root = _pathlib.Path(__file__).parent.parent / "models"
    _sqpe_candidates = [
        _model_root / "sqpe_v17" / "sqpe_v17.pkl",
        _model_root / "sqpe_v16" / "sqpe_v16.pkl",
    ]
    _sqpe_found = None
    for _p in _sqpe_candidates:
        if _p.exists():
            _sqpe_found = _p
            break
    if _sqpe_found is None:
        issues.append(
            f"SQPE model artifact missing — checked: "
            f"{[str(p.relative_to(_model_root.parent)) for p in _sqpe_candidates]}"
        )
        details["sqpe_model"] = "MISSING"
    else:
        try:
            _joblib.load(_sqpe_found)
            details["sqpe_model"] = f"LOADED ({_sqpe_found.name})"
        except Exception as _e:
            issues.append(f"SQPE model load failed ({_sqpe_found.name}): {_e}")
            details["sqpe_model"] = "CORRUPT"

    # ── Result ───────────────────────────────────────────────────────────────
    # Critical failures (503): DB unreachable, model missing/corrupt.
    # Warnings (200): stale scoring run, unknown last run — service is up but degraded.
    critical_keywords = ("Supabase unreachable", "SUPABASE_URL", "SQPE model")
    critical_issues = [i for i in issues if any(k in i for k in critical_keywords)]
    warning_issues = [i for i in issues if i not in critical_issues]

    if critical_issues:
        details["status"] = "FAIL"
        details["issues"] = issues
        return JSONResponse(status_code=503, content=details)

    if warning_issues:
        details["status"] = "DEGRADED"
        details["issues"] = warning_issues
        return JSONResponse(status_code=200, content=details)

    details["status"] = "healthy"
    return details


@app.get("/api/runtime-truth")
async def runtime_truth():
    """
    Phase 1 Runtime Truth Fingerprint.
    Exposes canonical paths, active ensemble profile, execution modes, and git commit.
    """
    from app.core.runtime_env import get_commit_sha
    from app.core.safety_guards import run_safety_scan

    return {
        "scoring_path": "app/pipelines/score_daily_runner.py",
        "sigma_path": "app/pipelines/sigma_runner.py",
        "ingest_path": "app/pipelines/results_ingest_runner.py",
        "modes": {
            "g_shadow_mode": os.getenv("VELO_G_SHADOW_MODE", "shadow"),
            "execution_mode": os.getenv("VELO_EXECUTION_MODE", "PAPER"),
            "betfair_mode": os.getenv("BETFAIR_MODE", "PAPER"),
        },
        "safety": {
            "forbidden_import_check": "PASS" if run_safety_scan() else "FAIL",
            "live_execution_blocked": True,
        },
        "learning_governance": {
            "loop_status": {
                "scoring": "ACTIVE_LIVE",
                "reconciliation": "ACTIVE_LIVE",
                "evidence_accumulation": "ACTIVE_SHADOW",
                "autonomous_learning": "DISABLED_MANUAL_ONLY",
            },
            "components": {
                "sqpe_v17": "LIVE_WEIGHTED",
                "improvement": "LIVE_WEIGHTED",
                "market_deception": "LIVE_WEIGHTED",
                "place_prob": "LIVE_VISIBLE_ONLY",
                "playbook_g": "SHADOW_ONLY",
                "no_vp_composite": "SHADOW_ONLY",
            },
        },
        "ensemble_profile": "core_v0_or_passport + sqpe_v17",  # Hardcoded active profiles
        "git_commit": get_commit_sha(),
    }


# ── Continuity endpoint — machine-readable session state for cold context pickup ──
@app.get("/api/continuity")
async def continuity_state(date: str = Query(default=None)):
    """
    Machine-readable session state for cold context pickup.

    Returns the canonical system state needed to resume a session without
    re-reading the entire ONE_TRUTH.md. Covers:
    - Current scoring status and last pipeline run
    - Learning gate status and shadow model progress
    - Active model weights and ensemble profile
    - Last sigma scorecard summary
    - Safety gate states
    - Git commit and deployment fingerprint

    This is the endpoint /velo/continuity on the Cloudflare edge worker proxies to.
    """
    import json as _json
    import pathlib as _pathlib
    import urllib.parse as _up

    from app.core.runtime_env import get_commit_sha

    target_date = date or utc_now().strftime("%Y-%m-%d")
    root = _pathlib.Path(__file__).parent.parent

    # ── Pipeline run status ──────────────────────────────────────────────────
    pipeline_status: dict = {"status": "unknown", "source": "unavailable"}
    try:
        sb_url = os.getenv("SUPABASE_URL", "").rstrip("/")
        sb_key = (
            os.getenv("SUPABASE_SERVICE_ROLE_KEY")
            or os.getenv("SUPABASE_SERVICE_KEY", "")
            or os.getenv("SUPABASE_KEY", "")
        )
        if sb_url and sb_key:
            qs = _up.urlencode(
                {
                    "select": "id,service_name,run_state,status,source_date,created_at",
                    "order": "created_at.desc",
                    "limit": "5",
                }
            )
            req = urllib.request.Request(
                f"{sb_url}/rest/v1/pipeline_runs?{qs}",
                headers={
                    "apikey": sb_key,
                    "Authorization": f"Bearer {sb_key}",
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                rows = json.loads(r.read())
            pipeline_status = {"status": "ok", "recent_runs": rows, "source": "supabase"}
    except Exception as e:
        pipeline_status = {"status": "error", "error": str(e), "source": "supabase"}

    # ── Latest sigma scorecard ───────────────────────────────────────────────
    sigma_summary: dict = {"status": "unavailable"}
    try:
        sigma_path = root / "data" / "doctrine_market_scorecard_latest.json"
        if sigma_path.exists():
            sigma_summary = _json.loads(sigma_path.read_text(encoding="utf-8"))
            sigma_summary["source"] = "local_file"
    except Exception as e:
        sigma_summary = {"status": "error", "error": str(e)}

    # ── Shadow model gate ────────────────────────────────────────────────────
    shadow_gate: dict = {"status": "unavailable"}
    try:
        gate_path = root / "data" / "shadow_model_forward_gate.json"
        if gate_path.exists():
            shadow_gate = _json.loads(gate_path.read_text(encoding="utf-8"))
            shadow_gate["source"] = "local_file"
    except Exception as e:
        shadow_gate = {"status": "error", "error": str(e)}

    # ── Sentient state (Playbook G) ──────────────────────────────────────────
    sentient_state: dict = {"status": "unavailable"}
    try:
        ss_path = root / "data" / "sentient_state.json"
        if ss_path.exists():
            raw = _json.loads(ss_path.read_text(encoding="utf-8"))
            # Surface only the summary fields — not the full doctrine corpus
            sentient_state = {
                "status": "ok",
                "appetite_state": raw.get("appetite_state", {}),
                "doctrine_strengths": dict(list(raw.get("doctrine_strengths", {}).items())[:5]),
                "source": "local_file",
            }
    except Exception as e:
        sentient_state = {"status": "error", "error": str(e)}

    return {
        "continuity_version": "1.0",
        "generated_at": utc_now_iso(),
        "target_date": target_date,
        "git_commit": get_commit_sha(),
        "system_modes": {
            "g_shadow_mode": os.getenv("VELO_G_SHADOW_MODE", "shadow"),
            "execution_mode": os.getenv("VELO_EXECUTION_MODE", "PAPER"),
            "betfair_mode": os.getenv("BETFAIR_MODE", "PAPER"),
            "live_execution_blocked": True,
        },
        "learning_governance": {
            "scoring": "ACTIVE_LIVE",
            "reconciliation": "ACTIVE_LIVE",
            "evidence_accumulation": "ACTIVE_SHADOW",
            "autonomous_learning": "DISABLED_MANUAL_ONLY",
            "components": {
                "sqpe_v17": "LIVE_WEIGHTED",
                "improvement": "LIVE_WEIGHTED",
                "market_deception": "LIVE_WEIGHTED",
                "place_prob": "LIVE_VISIBLE_ONLY",
                "playbook_g": "SHADOW_ONLY",
                "no_vp_composite": "SHADOW_ONLY",
            },
        },
        "pipeline_status": pipeline_status,
        "sigma_summary": sigma_summary,
        "shadow_gate": shadow_gate,
        "sentient_state": sentient_state,
        "key_docs": {
            "one_truth": "docs/current/ONE_TRUTH.md",
            "system_map": "docs/current/SYSTEM_MAP.md",
            "next_actions": "docs/current/NEXT_ACTIONS.md",
            "current_state": "docs/current/CURRENT_STATE.md",
        },
    }


# ── Scoring trigger — called by GitHub Actions scheduler ─────────────────────
@app.post("/api/trigger/score-daily", status_code=202)
async def trigger_score_daily(request: Request, x_trigger_secret: str = Header(None)):
    """
    Trigger daily scoring run from an external scheduler (GitHub Actions).
    Returns 202 immediately — scoring runs as a background subprocess.

    Required header: X-Trigger-Secret matching TRIGGER_SCORE_SECRET env var.
    Optional JSON body: {"trigger_source": "...", "target_date": "YYYY-MM-DD"}
    """
    trigger_secret = os.getenv("TRIGGER_SCORE_SECRET", "")
    if not trigger_secret:
        logger.error("TRIGGER_SCORE_SECRET not configured — trigger endpoint disabled")
        raise HTTPException(status_code=503, detail="Trigger not configured on this server")
    if not _secrets_match(x_trigger_secret, trigger_secret):
        logger.warning("Trigger attempt with invalid secret")
        raise HTTPException(status_code=401, detail="Invalid trigger secret")

    body: dict = {}
    try:
        body = await request.json()
    except Exception:
        pass

    trigger_source = body.get("trigger_source") or "api_manual"
    target_date = _validate_target_date_or_empty(body.get("target_date"))

    source_date = target_date or utc_now().strftime("%Y-%m-%d")
    script_path = pathlib.Path(__file__).parent.parent / "app" / "pipelines" / "score_daily_runner.py"
    if not script_path.exists():
        raise HTTPException(status_code=500, detail=f"Scoring script not found: {script_path}")

    claim = _claim_trigger_run(
        service_name=_TRIGGER_SERVICE_CONFIG["score_daily"]["service_name"],
        run_type=_TRIGGER_SERVICE_CONFIG["score_daily"]["run_type"],
        source_date=source_date,
        trigger_source=trigger_source,
    )
    if claim["status"] == "duplicate":
        return JSONResponse(
            status_code=409,
            content={
                "status": "already_running",
                "service": "score-daily",
                "trigger_source": trigger_source,
                "target_date": source_date,
                "run_id": claim["run_id"],
                "detail": claim.get("detail"),
            },
        )

    run_id = claim["run_id"]
    try:
        proc, log_path = _spawn_trigger_subprocess(
            script_path=script_path,
            trigger_source=trigger_source,
            target_date=target_date,
            service_name="score_daily",
            run_id=run_id,
        )
    except Exception as exc:
        _patch_pipeline_run(
            run_id,
            {
                "run_state": "completed",
                "status": "FAIL",
                "finished_at": utc_now_iso(),
                "error_message": f"trigger spawn failed: {exc}",
            },
        )
        raise

    logger.info(
        "Scoring triggered — source=%s pid=%d target_date=%s log=%s",
        trigger_source,
        proc.pid,
        target_date or "today",
        log_path,
    )

    return JSONResponse(
        status_code=202,
        content={
            "status": "triggered",
            "service": "score-daily",
            "trigger_source": trigger_source,
            "target_date": source_date,
            "run_id": run_id,
            "pid": proc.pid,
            "log_path": str(log_path),
        },
    )


# ── Sigma trigger — called by GitHub Actions at 21:00 UTC ────────────────────
# /api/trigger/sigma      → run_results_sigma.py  (lightweight stdlib reconciliation)
# /api/trigger/sigma-daily → close_sigma_loops.py (full reconciliation + Zep + G feed)
@app.post("/api/trigger/sigma", status_code=202)
async def trigger_sigma(request: Request, x_trigger_secret: str = Header(None)):
    """
    Trigger sigma reconciliation via run_results_sigma.py.
    Returns 202 immediately — sigma runs as a background subprocess.

    Required header: X-Trigger-Secret matching TRIGGER_SCORE_SECRET env var.
    Optional JSON body: {"trigger_source": "...", "target_date": "YYYY-MM-DD"}
    """
    trigger_secret = os.getenv("TRIGGER_SCORE_SECRET", "")
    if not trigger_secret:
        logger.error("TRIGGER_SCORE_SECRET not configured — sigma trigger disabled")
        raise HTTPException(status_code=503, detail="Trigger not configured on this server")
    if not _secrets_match(x_trigger_secret, trigger_secret):
        logger.warning("Sigma trigger attempt with invalid secret")
        raise HTTPException(status_code=401, detail="Invalid trigger secret")

    body: dict = {}
    try:
        body = await request.json()
    except Exception:
        pass

    trigger_source = body.get("trigger_source") or "api_manual"
    target_date = _validate_target_date_or_empty(body.get("target_date"))

    source_date = target_date or utc_now().strftime("%Y-%m-%d")
    script_path = pathlib.Path(__file__).parent.parent / "app" / "pipelines" / "sigma_runner.py"
    if not script_path.exists():
        raise HTTPException(status_code=500, detail=f"Sigma script not found: {script_path}")

    claim = _claim_trigger_run(
        service_name=_TRIGGER_SERVICE_CONFIG["sigma"]["service_name"],
        run_type=_TRIGGER_SERVICE_CONFIG["sigma"]["run_type"],
        source_date=source_date,
        trigger_source=trigger_source,
    )
    if claim["status"] == "duplicate":
        return JSONResponse(
            status_code=409,
            content={
                "status": "already_running",
                "service": "sigma",
                "trigger_source": trigger_source,
                "target_date": source_date,
                "run_id": claim["run_id"],
                "detail": claim.get("detail"),
            },
        )
    run_id = claim["run_id"]
    try:
        proc, log_path = _spawn_trigger_subprocess(
            script_path=script_path,
            trigger_source=trigger_source,
            target_date=target_date,
            service_name="sigma",
            run_id=run_id,
        )
    except Exception as exc:
        _patch_pipeline_run(
            run_id,
            {
                "run_state": "completed",
                "status": "FAIL",
                "finished_at": utc_now_iso(),
                "error_message": f"trigger spawn failed: {exc}",
            },
        )
        raise

    logger.info(
        "Sigma triggered — source=%s pid=%d target_date=%s log=%s",
        trigger_source,
        proc.pid,
        target_date or "today",
        log_path,
    )

    return JSONResponse(
        status_code=202,
        content={
            "status": "triggered",
            "service": "sigma",
            "trigger_source": trigger_source,
            "target_date": source_date,
            "run_id": run_id,
            "pid": proc.pid,
            "log_path": str(log_path),
        },
    )


@app.post("/api/trigger/sigma-daily", status_code=202)
async def trigger_sigma_daily(request: Request, x_trigger_secret: str = Header(None)):
    """
    Trigger full sigma reconciliation via close_sigma_loops.py.
    Writes race_results, runner_results, velo_post_race_reviews, sigma_audits,
    learned_patterns, Playbook G doctrine feed, Zep graph memory.
    Returns 202 immediately — sigma runs as a background subprocess.

    Required header: X-Trigger-Secret matching TRIGGER_SCORE_SECRET env var.
    Optional JSON body: {"trigger_source": "...", "target_date": "YYYY-MM-DD"}
    """
    trigger_secret = os.getenv("TRIGGER_SCORE_SECRET", "")
    if not trigger_secret:
        logger.error("TRIGGER_SCORE_SECRET not configured — sigma trigger endpoint disabled")
        raise HTTPException(status_code=503, detail="Trigger not configured on this server")
    if not _secrets_match(x_trigger_secret, trigger_secret):
        logger.warning("Sigma trigger attempt with invalid secret")
        raise HTTPException(status_code=401, detail="Invalid trigger secret")

    body: dict = {}
    try:
        body = await request.json()
    except Exception:
        pass

    body.get("trigger_source") or "api_manual"
    target_date = _validate_target_date_or_empty(body.get("target_date"))

    target_date or utc_now().strftime("%Y-%m-%d")
    raise HTTPException(status_code=501, detail="sigma-daily script (close_sigma_loops.py) is archived/disabled.")


# ── Spotlight PDF Upload ──────────────────────────────────────────────────────


@app.post("/api/upload/spotlight", status_code=202)
async def upload_spotlight_pdf(
    file: UploadFile = File(...),
    x_trigger_secret: str = Header(None),
):
    """
    Upload a Racing Post Spotlight PDF (F_0016_XX) for NLP parsing.
    The PDF is saved to data/incoming_pdfs/ and parsed immediately.
    Returns parsed horse count and NLP summary.

    Required header: X-Trigger-Secret matching TRIGGER_SCORE_SECRET env var.
    """
    trigger_secret = os.getenv("TRIGGER_SCORE_SECRET", "")
    if not trigger_secret:
        raise HTTPException(status_code=503, detail="Trigger not configured on this server")
    if not _secrets_match(x_trigger_secret, trigger_secret):
        raise HTTPException(status_code=401, detail="Invalid trigger secret")

    if not file.filename or not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="File must be a PDF")

    # Save to incoming_pdfs
    incoming_dir = pathlib.Path(__file__).parent.parent / "data" / "incoming_pdfs"
    incoming_dir.mkdir(parents=True, exist_ok=True)
    dest = incoming_dir / file.filename
    content = await file.read()
    dest.write_bytes(content)
    logger.info(f"Spotlight PDF saved: {dest} ({len(content)} bytes)")

    # Parse in background
    script_path = pathlib.Path(__file__).parent.parent / "scripts" / "ingest_spotlight_pdf.py"
    if script_path.exists():
        proc = subprocess.Popen(
            [sys.executable, str(script_path), "--pdf", str(dest)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        logger.info(f"Spotlight parse triggered: pid={proc.pid}")
        return {
            "status": "accepted",
            "filename": file.filename,
            "size_bytes": len(content),
            "parse_pid": proc.pid,
            "message": "PDF saved and parse triggered. Check data/spotlight_parsed/ for output.",
        }
    else:
        return {
            "status": "saved_only",
            "filename": file.filename,
            "size_bytes": len(content),
            "message": "PDF saved but ingest_spotlight_pdf.py not found. Manual parse required.",
        }


# ── Governed Card Dashboard ───────────────────────────────────────────────────


def _select_observability_artifact(root: pathlib.Path, date_tag: str) -> tuple[pathlib.Path | None, dict | None]:
    """Prefer the newest usable run over later exception/debug artifacts."""
    ranked: list[tuple[int, str, float, pathlib.Path, dict]] = []
    for path in (root / "data").glob(f"velo_run_observability_{date_tag}*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        warnings = " ".join(str(item) for item in payload.get("warnings", []))
        usable = (
            payload.get("source_truth") not in {None, "", "SOURCE_UNKNOWN_BLOCK"}
            and payload.get("feature_health") != "BLOCKED"
            and "UNHANDLED_EXCEPTION" not in warnings
        )
        timestamp = str(payload.get("timestamp") or payload.get("generated_at") or "")
        ranked.append((int(usable), timestamp, path.stat().st_mtime, path, payload))
    if not ranked:
        return None, None
    _, _, _, path, payload = max(ranked, key=lambda item: item[:3])
    return path, payload


def _resolve_rp_injection_path(root: pathlib.Path, target_date: str) -> pathlib.Path | None:
    """Resolve the exact-date RP injection across current and legacy layouts."""
    parsed_root = root / "data" / "racing_post_account_parsed"
    candidates = [
        parsed_root / f"live-full-racepages-{target_date}" / "racecard_injection.json",
        parsed_root / target_date / "racecard_injection.json",
    ]
    candidates.extend(sorted(parsed_root.glob(f"*{target_date}*/racecard_injection.json"), reverse=True))
    return next((path for path in candidates if path.exists()), None)


@app.get("/api/dashboard/truth-summary")
async def dashboard_truth_summary(date: str = Query(default=None)):
    """
    Return a read-only truth summary for the dashboard.
    Gathers metrics from local artifacts and Supabase.
    """
    target_date = date or utc_now().strftime("%Y-%m-%d")
    date_tag = target_date.replace("-", "_")
    root = pathlib.Path(__file__).parent.parent

    # 1. Base Truths
    res = {
        "operational_date": target_date,
        "live_velo_status": "UNKNOWN",
        "races_scored": 0,
        "runners_scored": 0,
        "source_truth_label": "UNKNOWN",
        "observability_status": "MISSING",
        "supabase_persistence_status": "UNKNOWN",
        "supabase_readback_verified": "UNKNOWN",
        "telegram_status": "DISABLED",
        "rpr_violation_count": 0,
        "sp_violation_count": 0,
        "old_velo_source_gate_status": "MISSING",
        "old_velo_source_gate_blocked_reason": None,
        "old_velo_source_gate_missing": {},
        "new_build_status": "MISSING",
        "truth_packet_status": "MISSING",
        "truth_packet_alert_required": None,
        "passport_coverage_pct": 0.0,
        "intent_coverage_pct": 0.0,
        "jockey_coverage_pct": 0.0,
        "sigma_status": "MISSING",
        "latest_sigma_sr": 0.0,
        "latest_sigma_frame": 0.0,
        "sidecar_league_status": "MISSING",
        "doctrine_scorecard_status": "MISSING",
        "shadow_lanes_status": "MISSING",
        "shadow_lanes": {},
        "security_status": "PASS",
        "stale_data_warnings": [],
        "source_files_used": [],
        "generated_at": utc_now_iso(),
    }

    # 2. Live VÉLØ Observability
    obs_path, obs_data = _select_observability_artifact(root, date_tag)
    if obs_path and obs_data:
        try:
            res["live_velo_status"] = obs_data.get("status") or obs_data.get("decision_tier_status", "UNKNOWN")
            res["source_truth_label"] = obs_data.get("source_truth", "UNKNOWN")
            res["observability_status"] = "PASS"
            res["source_files_used"].append(obs_path.name)
            # Find RPR/SP violations in degraded reasons or similar
            reasons = obs_data.get("degraded_reasons", [])
            res["rpr_violation_count"] = sum(1 for r in reasons if "RPR" in r.upper())
            res["sp_violation_count"] = sum(1 for r in reasons if "SP" in r.upper())
        except Exception:
            res["observability_status"] = "ERROR"

    # 2.1 Jockey Coverage Check (Emergency Visibility)
    inj_path = _resolve_rp_injection_path(root, target_date)
    if inj_path:
        try:
            inj_data = json.loads(inj_path.read_text(encoding="utf-8"))
            runners = [run for r in inj_data.get("races", []) for run in r.get("runners", [])]
            if runners:
                found = sum(1 for r in runners if r.get("jockey"))
                res["jockey_coverage_pct"] = round((found / len(runners)) * 100, 1)
                if res["jockey_coverage_pct"] < 50:
                    res["stale_data_warnings"].append(f"CRITICAL: Jockey coverage only {res['jockey_coverage_pct']}%")
        except Exception:
            pass

    # 3. Verdicts / Scored Counts
    verdicts_path = root / "data" / f"velo_prime_verdicts_{date_tag}.json"
    if verdicts_path.exists():
        try:
            v_data = json.loads(verdicts_path.read_text(encoding="utf-8"))
            res["races_scored"] = len(v_data)
            res["runners_scored"] = sum(int(v.get("scored") or len(v.get("full_analysis", []))) for v in v_data)
            if res["races_scored"] > 0 and res["live_velo_status"] == "UNKNOWN":
                res["live_velo_status"] = "PASS"
            res["source_files_used"].append(verdicts_path.name)
        except Exception:
            pass

    truth_path = root / "data" / f"velo_daily_run_truth_{date_tag}.json"
    if truth_path.exists():
        try:
            truth_data = json.loads(truth_path.read_text(encoding="utf-8"))
            res["truth_packet_status"] = truth_data.get("status", "UNKNOWN")
            res["truth_packet_alert_required"] = truth_data.get("alert_required")
            res["source_files_used"].append(truth_path.name)
            if truth_data.get("alert_required"):
                res["stale_data_warnings"].append(f"Truth packet alert: {truth_data.get('status', 'UNKNOWN')}")
        except Exception:
            res["truth_packet_status"] = "ERROR"

    old_velo_gate_path = root / "data" / "reports" / f"old_velo_rp_newspaper_file_gate_{date_tag}.json"
    if old_velo_gate_path.exists():
        try:
            gate_data = json.loads(old_velo_gate_path.read_text(encoding="utf-8"))
            res["old_velo_source_gate_status"] = gate_data.get("status", "UNKNOWN")
            res["old_velo_source_gate_blocked_reason"] = gate_data.get("blocked_reason")
            res["old_velo_source_gate_missing"] = {
                venue: info.get("missing", [])
                for venue, info in (gate_data.get("venues") or {}).items()
                if info.get("missing")
            }
            res["source_files_used"].append(f"reports/{old_velo_gate_path.name}")
            if gate_data.get("status") != "PASS":
                reason = gate_data.get("blocked_reason") or "Old VELO RP newspaper source gate did not pass"
                res["stale_data_warnings"].append(reason)
        except Exception:
            res["old_velo_source_gate_status"] = "ERROR"

    # 4. Supabase Status
    sb_url, sb_key = _pipeline_run_api_config()
    if sb_url and sb_key:
        status_code, pipeline_body = _pipeline_request(
            "GET",
            f"/pipeline_runs?select=status,run_state,races_processed,runners_processed,commit_sha"
            f"&source_date=eq.{target_date}&order=finished_at.desc&limit=1",
        )
        if status_code == 200:
            res["supabase_persistence_status"] = "CONNECTED"
            res["supabase_readback_verified"] = "PASS"
            try:
                pipeline_rows = json.loads(pipeline_body.decode("utf-8"))
                if pipeline_rows:
                    terminal = pipeline_rows[0]
                    res["races_scored"] = int(terminal.get("races_processed") or 0)
                    res["runners_scored"] = int(terminal.get("runners_processed") or 0)
                    res["live_velo_status"] = terminal.get("status") or terminal.get("run_state") or "UNKNOWN"
                    res["source_files_used"].append("supabase:pipeline_runs")
            except (ValueError, TypeError, json.JSONDecodeError):
                pass
        else:
            res["supabase_persistence_status"] = "DISCONNECTED"

    # 5. Telegram Status
    if os.getenv("TELEGRAM_BOT_TOKEN"):
        res["telegram_status"] = "ACTIVE"

    # 6. New Build Status
    nb_path = root / "data" / "new_build" / "reports" / f"two_lane_readiness_{date_tag}.json"
    if nb_path.exists():
        try:
            nb_data = json.loads(nb_path.read_text(encoding="utf-8"))
            res["new_build_status"] = nb_data.get("overall_status") or nb_data.get("status", "READY")
            scorecards = nb_data.get("race_day_scorecards") or []
            if scorecards:
                res["passport_coverage_pct"] = round(
                    sum(float(row.get("passport_coverage_pct") or 0) for row in scorecards) / len(scorecards),
                    2,
                )
            else:
                res["passport_coverage_pct"] = nb_data.get("passport_coverage_pct", 0.0)
            res["intent_coverage_pct"] = (nb_data.get("intent_coverage") or {}).get("coverage_pct") or nb_data.get(
                "intent_coverage_pct", 0.0
            )
            res["source_files_used"].append(f"new_build/reports/{nb_path.name}")
        except Exception:
            res["new_build_status"] = "ERROR"
    elif sb_url and sb_key:
        status_code, canonical_body = _pipeline_request(
            "GET",
            f"/canonical_model_scorecards?select=race_id&run_date=eq.{target_date}"
            "&model_name=eq.NEW_BUILD_LANE_A_MODEL&rank=eq.1&limit=1",
        )
        if status_code == 200:
            try:
                if json.loads(canonical_body.decode("utf-8")):
                    res["new_build_status"] = "FOUND"
                    res["source_files_used"].append("supabase:canonical_model_scorecards")
            except (ValueError, TypeError, json.JSONDecodeError):
                pass

    # 7. Sigma Status
    sigma_path = root / "data" / "sigma_results" / f"sigma_results_{date_tag}.json"
    if sigma_path.exists():
        try:
            sigma_data = json.loads(sigma_path.read_text(encoding="utf-8"))
            res["sigma_status"] = sigma_data.get("sigma_status", "PASS")
            res["latest_sigma_sr"] = sigma_data.get("sr", 0.0)
            res["latest_sigma_frame"] = sigma_data.get("frame_rate", 0.0)
            res["source_files_used"].append(f"sigma_results/{sigma_path.name}")
        except Exception:
            res["sigma_status"] = "ERROR"

    # 8. Sidecar League
    sidecar_path = root / "app" / "static" / "dashboard" / "sidecar_stack_latest.json"
    if sidecar_path.exists():
        try:
            s_data = json.loads(sidecar_path.read_text(encoding="utf-8"))
            if s_data.get("date") == target_date:
                res["sidecar_league_status"] = "CURRENT"
            else:
                res["sidecar_league_status"] = "STALE"
                # A deploy-time legacy sidecar is not production truth.  When
                # today's durable pipeline row exists, do not present that old
                # image-layer file as if the cloud race day itself were stale.
                if res["races_scored"] == 0:
                    res["stale_data_warnings"].append(f"Legacy local sidecar is for {s_data.get('date')}")
            res["source_files_used"].append(f"static/dashboard/{sidecar_path.name}")
        except Exception:
            res["sidecar_league_status"] = "ERROR"

    # 9. Doctrine Scorecard
    doctrine_path = root / "data" / "doctrine_scorecard_latest.json"
    if doctrine_path.exists():
        res["doctrine_scorecard_status"] = "PRESENT"
        res["source_files_used"].append(doctrine_path.name)

    shadow_path = root / "data" / "router_shadow_audit_latest.csv"
    if shadow_path.exists():
        try:
            import csv

            with shadow_path.open("r", encoding="utf-8-sig") as handle:
                shadow_rows = list(csv.DictReader(handle))
            for row in shadow_rows:
                lane = row.get("label")
                if lane:
                    res["shadow_lanes"][lane] = {
                        "n": int(float(row.get("n") or 0)),
                        "strike_rate": float(row.get("sr") or 0),
                        "frame_rate": float(row.get("fr") or 0),
                        "roi": float(row.get("roi") or 0),
                        "state": row.get("lane_state") or row.get("status") or "UNKNOWN",
                    }
            res["shadow_lanes_status"] = "CURRENT_CUMULATIVE"
            res["source_files_used"].append(shadow_path.name)
        except Exception:
            res["shadow_lanes_status"] = "ERROR"

    return res


_NO_STORE_HEADERS = {"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"}


def _report_artifact(artifact_type: str, date: str | None, local_path: pathlib.Path | None):
    """Return (payload, source) for a dashboard report file, or (None, None).

    These routes used to read data/ files only. Railway has no data/ beyond what
    git carried at deploy time, so there they served stale copies or 404s while
    the laptop looked fine (found 2026-09-13). scripts/ops/persist_daily_artifacts.py
    now copies the files to public.velo_report_artifacts; this reads that row
    (exact date, or the newest when date is None) AND the local file, and serves
    whichever is newer -- so a pending persist never makes the laptop regress and
    Railway gets the current copy.
    """
    row = None
    url, key = resolve_supabase_url(), resolve_supabase_service_key()
    if url and key:
        query = f"select=payload,run_date,source_mtime&artifact_type=eq.{artifact_type}"
        query += f"&run_date=eq.{date}" if date else ""
        req = urllib.request.Request(
            f"{url}/rest/v1/velo_report_artifacts?{query}&order=run_date.desc&limit=1",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                rows = json.loads(resp.read())
            row = rows[0] if rows else None
        except Exception as exc:
            logger.warning("velo_report_artifacts read failed for %s %s: %s", artifact_type, date, exc)
    # On Railway every data file is a git checkout stamped with deploy time, so a stale
    # tracked "latest" file always looks newer than the persisted row (seen 2026-09-13:
    # sidecar stack served from 2026-07-25). There, Supabase wins whenever it has a row.
    on_railway = bool(
        os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_ENVIRONMENT_NAME") or os.getenv("RAILWAY_SERVICE_ID")
    )
    if row is not None and on_railway:
        return row["payload"], "supabase_report_artifacts"
    if local_path is not None and local_path.exists():
        local_mtime = datetime.fromtimestamp(local_path.stat().st_mtime, tz=UTC)
        try:
            remote_mtime = datetime.fromisoformat(str(row["source_mtime"])) if row and row.get("source_mtime") else None
        except ValueError:
            remote_mtime = None
        if row is None or remote_mtime is None or local_mtime.timestamp() > remote_mtime.timestamp() + 1:
            return json.loads(local_path.read_text(encoding="utf-8")), "local_file"
    if row is not None:
        return row["payload"], "supabase_report_artifacts"
    return None, None


@app.get("/dashboard", include_in_schema=False)
async def dashboard():
    """Serve the Governed Card Dashboard UI.

    Explicit no-store: this HTML and every dashboard data endpoint below
    change throughout race day, but FileResponse only ever sent ETag/
    Last-Modified with no Cache-Control -- browsers are then free to serve
    a stale cached copy indefinitely under heuristic caching without ever
    re-checking the server, which silently hides every fix made after the
    first load (found 2026-07-26: operator kept seeing pre-fix dashboard
    state no matter how many server-side bugs were fixed and verified)."""
    html_path = pathlib.Path(__file__).parent / "static" / "dashboard" / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Dashboard not found")
    return FileResponse(str(html_path), media_type="text/html", headers=_NO_STORE_HEADERS)


@app.get("/sidecar_stack_latest.json", include_in_schema=False)
async def dashboard_sidecar_stack():
    """Serve the generated sidecar stack consumed by dashboard panels A-D."""
    sidecar_path = pathlib.Path(__file__).parent / "static" / "dashboard" / "sidecar_stack_latest.json"
    payload, _source = _report_artifact("sidecar_stack", None, sidecar_path)
    if payload is None:
        raise HTTPException(status_code=404, detail="Dashboard sidecar stack not found")
    return JSONResponse(payload, headers=_NO_STORE_HEADERS)


@app.get("/rpdc_gate_card_latest.json", include_in_schema=False)
async def rpdc_gate_card(date: str = Query(default=None)):
    """Serve the RPDC RS>=1.5 advisory gate card for the dashboard.

    Verified clean of the 2026-07-27 RPDC look-ahead leak (see
    docs/current/ONE_TRUTH.md Phase A-D section) -- the calibration figure
    baked into the response was traced against every historical
    rescore/backfill run with zero overlap. Advisory only, no scoring or
    staking impact. Same dated-file-first pattern as the three-option card."""
    reports_dir = pathlib.Path(__file__).parent.parent / "data" / "reports"
    if date:
        payload, _source = _report_artifact(
            "rpdc_gate_card", date, reports_dir / f"rpdc_gate_card_{date.replace('-', '_')}.json"
        )
        if payload is not None:
            return JSONResponse(payload, headers=_NO_STORE_HEADERS)
    payload, _source = _report_artifact("rpdc_gate_card", None, reports_dir / "rpdc_gate_card_latest.json")
    if payload is None:
        raise HTTPException(status_code=404, detail="RPDC gate card not found")
    return JSONResponse(payload, headers=_NO_STORE_HEADERS)


@app.get("/rpdc_tag_matched_control.json", include_in_schema=False)
async def rpdc_tag_matched_control(date: str = Query(default=None)):
    """Serve the dated RPDC same-race matched-control research report.

    The report is created only after results ingestion from the immutable
    pre-race tag ledger.  This route is display-only: it cannot calculate new
    tags, alter a score, or turn descriptive results into a promotion or
    betting instruction.
    """
    if not date:
        raise HTTPException(status_code=400, detail="date is required for RPDC matched-control evidence")
    try:
        datetime.fromisoformat(date)
    except ValueError:
        raise HTTPException(status_code=400, detail="date must be YYYY-MM-DD") from None
    reports_dir = pathlib.Path(__file__).parent.parent / "data" / "reports"
    payload, source = _report_artifact(
        "rpdc_tag_matched_control",
        date,
        reports_dir / f"rpdc_tag_matched_control_{date.replace('-', '_')}.json",
    )
    if payload is None:
        return JSONResponse(
            {
                "date": date,
                "status": "NOT_AVAILABLE_FOR_REQUESTED_DATE",
                "tag_scorecards": [],
                "source": None,
                "guardrails": {
                    "outcome_only": True,
                    "same_race_controls_only": True,
                    "scoring_effect": "NONE",
                    "promotion_effect": "NONE",
                },
            },
            headers=_NO_STORE_HEADERS,
        )
    response = dict(payload)
    response["source"] = source
    return JSONResponse(response, headers=_NO_STORE_HEADERS)


@app.get("/rpdc_tag_matched_control_cumulative.json", include_in_schema=False)
async def rpdc_tag_matched_control_cumulative(date: str = Query(default=None)):
    """Serve the dated cumulative RPDC matched-control research scorecard."""
    if not date:
        raise HTTPException(status_code=400, detail="date is required for cumulative RPDC evidence")
    try:
        datetime.fromisoformat(date)
    except ValueError:
        raise HTTPException(status_code=400, detail="date must be YYYY-MM-DD") from None
    reports_dir = pathlib.Path(__file__).parent.parent / "data" / "reports"
    payload, source = _report_artifact(
        "rpdc_tag_matched_control_cumulative",
        date,
        reports_dir / f"rpdc_tag_matched_control_cumulative_{date.replace('-', '_')}.json",
    )
    if payload is None:
        return JSONResponse(
            {"as_of_date": date, "status": "NOT_AVAILABLE_FOR_REQUESTED_DATE", "tag_scorecards": [], "source": None},
            headers=_NO_STORE_HEADERS,
        )
    response = dict(payload)
    response["source"] = source
    return JSONResponse(response, headers=_NO_STORE_HEADERS)


@app.get("/horse_journey_matched_control.json", include_in_schema=False)
async def horse_journey_matched_control(date: str = Query(default=None)):
    """Serve the dated, post-settlement Horse Journey evidence report.

    It is generated from append-only pre-off packets and exact-identity results
    only.  The endpoint deliberately returns an explicit unavailable status
    instead of substituting a different day's evidence.
    """
    if not date:
        raise HTTPException(status_code=400, detail="date is required for Horse Journey matched-control evidence")
    try:
        datetime.fromisoformat(date)
    except ValueError:
        raise HTTPException(status_code=400, detail="date must be YYYY-MM-DD") from None
    reports_dir = pathlib.Path(__file__).parent.parent / "data" / "reports"
    payload, source = _report_artifact(
        "horse_journey_matched_control",
        date,
        reports_dir / f"horse_journey_matched_control_{date.replace('-', '_')}.json",
    )
    if payload is None:
        return JSONResponse(
            {
                "date": date,
                "status": "NOT_AVAILABLE_FOR_REQUESTED_DATE",
                "tag_scorecards": [],
                "source": None,
                "guardrails": {
                    "source": "append_only_rich_context_packets_pre_off_only",
                    "same_race_controls_only": True,
                    "scoring_effect": "NONE",
                    "promotion_effect": "NONE",
                    "execution_effect": "NONE",
                },
            },
            headers=_NO_STORE_HEADERS,
        )
    response = dict(payload)
    response["source"] = source
    return JSONResponse(response, headers=_NO_STORE_HEADERS)


@app.get("/old_velo_three_option_card_latest.json", include_in_schema=False)
async def old_velo_three_option_card(date: str = Query(default=None)):
    """Serve the Old VELO WIN/PLACE/LONGSHOT operator card for the dashboard.

    The frontend always sends ?date=<requested card date>, but this route used
    to ignore it and unconditionally serve whichever day's run last overwrote
    _latest.json -- e.g. viewing 2026-07-25 after a 2026-07-26 run had already
    regenerated _latest.json silently showed no three-option data at all for
    2026-07-25, since the frontend's own course+time join key never matches
    across dates. Prefer the exact dated file; fall back to _latest.json only
    when no dated file exists (e.g. old data captured before this file was
    split, or dashboard viewed with no date param at all)."""
    reports_dir = pathlib.Path(__file__).parent.parent / "data" / "reports"
    if date:
        payload, _source = _report_artifact(
            "old_velo_three_option_card",
            date,
            reports_dir / f"old_velo_three_option_card_{date.replace('-', '_')}.json",
        )
        if payload is not None:
            return JSONResponse(payload, headers=_NO_STORE_HEADERS)
    payload, _source = _report_artifact(
        "old_velo_three_option_card", None, reports_dir / "old_velo_three_option_card_latest.json"
    )
    if payload is None:
        raise HTTPException(status_code=404, detail="Three-option card not found")
    return JSONResponse(payload, headers=_NO_STORE_HEADERS)


@app.get("/api/model-suggestions")
async def model_suggestions_proxy(date: str = Query(default=None)):
    """Same read-only, current-day model-suggestions join used by
    new_build_dashboard_server.py -- added here 2026-07-08 because the
    dashboard frontend (app/static/dashboard/index.html) fetches this exact
    path, but this server (app/main.py) never defined it, so the CHAMPION
    INTENT SHADOW panel always showed 'No Champion Intent data' regardless
    of whether the underlying scorecard existed. Reuses the exact same
    builder + numeric-race_id remap as the other server rather than
    duplicating the join logic."""
    import datetime as _dt

    from scripts.ops.model_suggestions_builder import build_model_suggestions
    from scripts.ops.new_build_dashboard_server import _remap_numeric_race_ids

    target = date or _dt.date.today().isoformat()
    return JSONResponse(_remap_numeric_race_ids(build_model_suggestions(target), target))


@app.get("/api/model-suggestions-race")
async def model_suggestions_race_proxy(date: str = Query(default=None), race_id: str = Query(default=None)):
    """Same as /api/model-suggestions, filtered to a single race_id."""
    import datetime as _dt

    from scripts.ops.model_suggestions_builder import build_model_suggestions

    target = date or _dt.date.today().isoformat()
    if not race_id:
        return JSONResponse({"status": "ERROR", "message": "race_id is required"}, status_code=400)
    return JSONResponse(build_model_suggestions(target, race_id=race_id))


@app.get("/api/doctrine-scorecard")
async def doctrine_scorecard_proxy():
    """Ported from new_build_dashboard_server.py 2026-07-08 (dashboard consolidation
    to a single server — see docs/current/ONE_TRUTH.md)."""
    path = pathlib.Path(__file__).parent.parent / "data" / "doctrine_scorecard_latest.json"
    payload, _source = _report_artifact("doctrine_scorecard", None, path)
    if payload is None:
        return JSONResponse(
            {
                "status": "NOT_FOUND",
                "message": "doctrine_scorecard_latest.json not found — run build_doctrine_market_scorecard.py first",
                "generated_at": utc_now_iso(),
                "no_scoring": True,
                "no_model_calls": True,
                "no_live_writes": True,
            },
            status_code=404,
        )
    return JSONResponse(payload)


@app.get("/api/canonical-scorecard")
async def canonical_scorecard_proxy(date: str = Query(default=None)):
    """Ported from new_build_dashboard_server.py 2026-07-08 (dashboard consolidation)."""
    import datetime as _dt

    from scripts.ops.new_build_dashboard_server import fetch_canonical_scorecard

    target = date or _dt.date.today().isoformat()
    rows = fetch_canonical_scorecard(target)
    return JSONResponse(
        {
            "date": target,
            "source_table": "public.canonical_model_scorecards",
            "count": len(rows),
            "rows": rows,
            "no_supabase_write": True,
        }
    )


@app.get("/api/prime-market-blind")
async def prime_market_blind_proxy(date: str = Query(default=None)):
    """The canonical, frozen picks for Prime and Market Blind Core only.

    This is a visibility route, not a scorer.  A missing Market Blind row must
    stay visibly missing; it is never substituted with Prime or fabricated from
    a later result.
    """
    import datetime as _dt

    target = date or _dt.date.today().isoformat()
    try:
        _dt.date.fromisoformat(target)
    except ValueError:
        return JSONResponse({"error": "date must be YYYY-MM-DD"}, status_code=400)
    models = "MAIN_VELO_PRIME,MARKET_BLIND_CORE_SHADOW_V1"
    rows = _sb_rest_rows(
        "canonical_model_scorecards?rank=eq.1"
        f"&run_date=eq.{target}&model_name=in.({models})"
        "&select=race_id,course,off_time,model_name,lane_name,horse,score,"
        "captured_odds_dec,price_source,created_at,tie_status,settlement_status"
        "&order=off_time.asc,model_name.asc&limit=1000"
    )
    if rows is None:
        return JSONResponse(
            {
                "status": "UNAVAILABLE",
                "date": target,
                "message": "Canonical pick read failed; no partial suggestions are displayed.",
                "stake_authorised": False,
                "promotion_eligible": False,
            },
            status_code=503,
        )
    # Canonical scorecards are the pick authority. Some legacy scorecard rows
    # intentionally carry no display metadata, so use the same frozen daily
    # pick index only to fill course/clock fields where it has an exact race id.
    # It never supplies a horse, score, or substitute Market Blind selection.
    display_rows = _sb_rest_rows(
        f"wake_velo_model_picks?race_date=eq.{target}&select=race_id,course,off_time&limit=2000"
    )
    display_by_race = {str(row.get("race_id")): row for row in (display_rows or []) if row.get("race_id") is not None}
    by_race: dict[str, dict[str, Any]] = {}
    for row in rows:
        display = display_by_race.get(str(row.get("race_id")), {})
        race = by_race.setdefault(
            str(row.get("race_id")),
            {
                "race_id": row.get("race_id"),
                "course": row.get("course") or display.get("course"),
                "off_time": row.get("off_time") or display.get("off_time"),
                "prime": None,
                "market_blind": None,
            },
        )
        name = row.get("model_name")
        if name == "MAIN_VELO_PRIME":
            race["prime"] = row
        elif name == "MARKET_BLIND_CORE_SHADOW_V1":
            race["market_blind"] = row
    prime_count = sum(1 for race in by_race.values() if race["prime"])
    market_blind_count = sum(1 for race in by_race.values() if race["market_blind"])
    return JSONResponse(
        {
            "status": "OK",
            "date": target,
            "source_table": "public.canonical_model_scorecards",
            "races": list(by_race.values()),
            "prime_frozen_picks": prime_count,
            "market_blind_frozen_picks": market_blind_count,
            "market_blind_status": ("SHADOW_FROZEN" if market_blind_count else "NOT_WRITTEN_FOR_DATE"),
            "market_blind_note": (
                "Market Blind Core is a forward shadow. It has no frozen canonical packet for this date."
                if not market_blind_count
                else "Forward shadow only; it does not affect Prime."
            ),
            "stake_authorised": False,
            "promotion_eligible": False,
            "no_supabase_write": True,
        },
        headers=_NO_STORE_HEADERS,
    )


@app.get("/api/model-performance")
async def model_performance_proxy(days: int = Query(default=365, ge=1, le=365)):
    """Rolling canonical top-pick results for every persisted model/lane.

    The endpoint is read-only and deliberately reports the captured date span.
    It never turns historical strike rate into a promotion or a staking signal.
    """
    import datetime as _dt

    from app.world_dashboard import model_performance_summary

    start = (_dt.date.today() - _dt.timedelta(days=days - 1)).isoformat()
    fields = (
        "model_name,lane_name,run_date,race_id,horse_id,result_position,settlement_status,win,frame,"
        "official_evaluation_eligible,subject_is_non_runner,truth_contract_version,stake_authorised"
    )
    rows = _sb_rest_all(
        f"canonical_model_scorecards?rank=eq.1&run_date=gte.{start}&select={fields}&order=run_date.asc,model_name.asc",
        page=1000,
        max_pages=60,
    )
    if rows is None:
        return JSONResponse(
            {
                "status": "UNAVAILABLE",
                "message": "Canonical performance read was incomplete; no partial leaderboard is shown.",
                "requested_days": days,
                "stake_authorised": False,
                "promotion_eligible": False,
            },
            status_code=503,
        )
    return JSONResponse(
        {
            "status": "OK",
            "as_of": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
            **model_performance_summary(rows, days),
            "stake_authorised": False,
            "promotion_eligible": False,
            "no_supabase_write": True,
        },
        headers=_NO_STORE_HEADERS,
    )


@app.get("/api/canonical-learning-events")
async def canonical_learning_events_proxy(date: str = Query(default=None)):
    """Ported from new_build_dashboard_server.py 2026-07-08 (dashboard consolidation)."""
    import datetime as _dt

    from scripts.ops.new_build_dashboard_server import fetch_canonical_learning_events

    target = date or _dt.date.today().isoformat()
    rows = fetch_canonical_learning_events(target)
    return JSONResponse(
        {
            "date": target,
            "source_table": "public.canonical_learning_events",
            "count": len(rows),
            "rows": rows,
            "no_supabase_write": True,
        }
    )


@app.get("/api/canonical-race-truth")
async def canonical_race_truth_proxy(date: str = Query(default=None), race_id: str = Query(default=None)):
    """Ported from new_build_dashboard_server.py 2026-07-08 (dashboard consolidation)."""
    import datetime as _dt

    from scripts.ops.new_build_dashboard_server import fetch_canonical_learning_events, fetch_canonical_scorecard

    target = date or _dt.date.today().isoformat()
    if not race_id:
        return JSONResponse({"status": "ERROR", "message": "race_id is required"}, status_code=400)
    scorecard_rows = [r for r in fetch_canonical_scorecard(target) if r.get("race_id") == race_id]
    learning_rows = [r for r in fetch_canonical_learning_events(target) if r.get("race_id") == race_id]
    return JSONResponse(
        {
            "date": target,
            "race_id": race_id,
            "source_tables": ["public.canonical_model_scorecards", "public.canonical_learning_events"],
            "scorecard_count": len(scorecard_rows),
            "learning_event_count": len(learning_rows),
            "scorecard_rows": scorecard_rows,
            "learning_events": learning_rows,
            "no_supabase_write": True,
        }
    )


@app.get("/api/plot-conviction")
async def plot_conviction_proxy(date: str = Query(default=None)):
    """Ported from new_build_dashboard_server.py 2026-07-18 (dashboard consolidation,
    same pattern as canonical-scorecard etc.). High-conviction RP PDF ratings-sheet
    picks (postdata_score / plot_conviction), enriched with Deep Race Agent V1's
    verdict where available. See HARD RULES #8-9 in THE_ONE_TRUTH.md."""
    from scripts.ops.new_build_dashboard_server import plot_conviction as _plot_conviction

    return await _plot_conviction(date=date)


@app.get("/api/midprice-shadow")
async def midprice_shadow(date: str = Query(default=None)):
    """Mid-Price Specialist shadow lane (2026-07-29): top pick per race from
    run_midprice_shadow_today.py's daily packet. ARCHIVE_CONTEXT_ONLY —
    display only, never staking. high_conviction flags the mp_prob>=0.30
    watch-gate subset (48.1% SR at breakeven ROI on the first n=27)."""
    import datetime as _dt

    d = date or _dt.date.today().isoformat()
    path = pathlib.Path(__file__).parent.parent / "data" / "reports" / f"midprice_shadow_{d.replace('-', '_')}.json"
    data, source = _report_artifact("midprice_shadow", d, path)
    if data is None:
        return {"date": d, "status": "NOT_RUN", "picks": []}
    picks = []
    for race in data.get("races", []):
        tp = race.get("top_pick")
        if not tp:
            continue
        prob = tp.get("midprice_prob") or 0
        picks.append(
            {
                "race_id": race.get("race_id"),
                "course": race.get("course"),
                "off": race.get("off"),
                "horse": tp.get("horse"),
                "midprice_prob": prob,
                "odds_decimal": tp.get("odds_decimal"),
                "high_conviction": bool(prob >= 0.30),
                "band_runner_count": race.get("band_runner_count"),
            }
        )
    picks.sort(key=lambda p: p["midprice_prob"], reverse=True)
    return {
        "date": d,
        "status": "OK",
        "model_version": data.get("model_version"),
        "trust_policy": data.get("trust_policy"),
        "source": source,
        "picks": picks,
    }


def _formfav_cache_shadow(date: str) -> dict | None:
    """Build a truthful pending card from the FormFav cache when enrichment is not persisted.

    The live FormFav worker stores race/form/prediction rows before the separate
    UK shadow job can enrich the canonical Racing Post card.  The dashboard used
    to hide the entire panel during that interval, which made a healthy cache
    look like a failed run.  This fallback deliberately reports a pending state
    and never presents the cache as completed VELO enrichment.
    """
    import datetime as _dt

    try:
        canonical_date = _dt.date.fromisoformat(date).isoformat()
    except (TypeError, ValueError):
        return None

    race_rows = _sb_rest_rows(
        "formfav_races?"
        f"race_date=eq.{canonical_date}&country=in.(gb,ie)"
        "&select=provider_race_key,track,race_number,start_time,metadata,status"
        "&order=start_time.asc&limit=5000"
    )
    if not race_rows:
        return None

    # The date is carried in the provider key rather than a dedicated column.
    # Keep the query broad and filter against the already date-scoped race keys.
    prediction_rows = (
        _sb_rest_rows(
            "formfav_predictions?"
            f"provider_race_key=like.*%3A{canonical_date}%3A*"
            "&select=provider_race_key,model_version,confidence,captured_at&limit=5000"
        )
        or []
    )
    runner_rows = (
        _sb_rest_rows(
            "formfav_runner_form?"
            f"provider_race_key=like.*%3A{canonical_date}%3A*"
            "&select=provider_race_key,scratched,form_payload&limit=5000"
        )
        or []
    )

    race_keys = {str(row.get("provider_race_key")) for row in race_rows if row.get("provider_race_key")}
    prediction_keys = {
        str(row.get("provider_race_key")) for row in prediction_rows if row.get("provider_race_key") in race_keys
    }
    runners_by_key: dict[str, list[dict]] = {}
    for row in runner_rows:
        key = str(row.get("provider_race_key") or "")
        if key in race_keys:
            runners_by_key.setdefault(key, []).append(row)

    def _payload(row: dict) -> dict:
        value = row.get("form_payload")
        return value if isinstance(value, dict) else {}

    def _coverage(rows: list[dict]) -> dict[str, int]:
        payloads = [_payload(row) for row in rows]
        return {
            "form": sum(1 for payload in payloads if payload.get("form")),
            "class_profile": sum(1 for payload in payloads if payload.get("classProfile")),
            "class_fit": sum(1 for payload in payloads if payload.get("raceClassFit")),
            "track_bias": 0,  # track-bias calls belong to the later shadow job
            "speed_map": sum(1 for payload in payloads if payload.get("speedMap")),
        }

    model_versions = sorted(
        {
            str(row.get("model_version"))
            for row in prediction_rows
            if row.get("provider_race_key") in race_keys and row.get("model_version")
        }
    )
    race_summaries = []
    totals = dict.fromkeys(("form", "class_profile", "class_fit", "track_bias", "speed_map"), 0)
    for race in race_rows:
        key = str(race.get("provider_race_key") or "")
        runners = runners_by_key.get(key, [])
        coverage = _coverage(runners)
        for field, count in coverage.items():
            totals[field] += count
        metadata = race.get("metadata") if isinstance(race.get("metadata"), dict) else {}
        race_summaries.append(
            {
                "race_id": key,
                "course": race.get("track"),
                "off_time": race.get("start_time"),
                "race_name": metadata.get("raceName"),
                "runner_count": len(runners) or metadata.get("numberOfRunners") or 0,
                "training_eligible_runners": 0,
                "mean_quality_score": None,
                "pace_scenario": None,
                "speedmap_coverage": (coverage["speed_map"] / len(runners) if runners else None),
                "feature_coverage": coverage,
            }
        )

    runners_count = sum(len(rows) for rows in runners_by_key.values())
    prediction_count = len(prediction_keys)
    status = (
        "FORMFAV_PREDICTIONS_READY_ENRICHMENT_PENDING"
        if prediction_count
        else "FORMFAV_RACES_READY_PREDICTIONS_PENDING"
    )
    return {
        "date": canonical_date,
        "status": "OK",
        "health_status": "PENDING",
        "artifact_status": status,
        "feature_schema_version": None,
        "trust_policy": "SHADOW_ONLY_NO_PRODUCTION_INFLUENCE",
        "source": "supabase_formfav_cache",
        "summary": {
            "races_primary": len(race_rows),
            "races_enriched": 0,
            "runners": runners_count,
            "training_eligible_runners": 0,
            "predictions_ready": prediction_count,
            "predictions_missing": max(len(race_rows) - prediction_count, 0),
            "prediction_model_version": ", ".join(model_versions) or None,
            "identity_mismatches": 0,
            "draw_conflicts": 0,
            "mean_quality_score": None,
            "coverage": totals,
            "track_bias_failures": 0,
            "upstream_error_count": 0,
            "enrichment_pending": True,
        },
        "races": race_summaries,
        "shadow_only": True,
        "production_influence": False,
        "stake_authorised": False,
        "promotion_eligible": False,
    }


@app.get("/api/formfav-shadow")
async def formfav_shadow(date: str = Query(default=None)):
    """Read-only FormFav feature coverage for the operator dashboard.

    The underlying packet is additive pre-race evidence.  This endpoint returns
    compact race summaries only: it never presents FormFav as a selection lane,
    never changes Prime probabilities, and never authorises staking or promotion.
    """
    import datetime as _dt

    d = date or _dt.date.today().isoformat()
    path = (
        pathlib.Path(__file__).parent.parent
        / "data"
        / "reports"
        / f"formfav_uk_shadow_features_{d.replace('-', '_')}.json"
    )
    data, source = _report_artifact("formfav_uk_shadow_features", d, path)
    boundary = {
        "shadow_only": True,
        "production_influence": False,
        "stake_authorised": False,
        "promotion_eligible": False,
    }
    if data is None:
        pending = _formfav_cache_shadow(d)
        if pending is not None:
            return pending
        return {
            "date": d,
            "status": "NOT_RUN",
            "health_status": "FAIL",
            "artifact_status": "MISSING",
            "trust_policy": "SHADOW_ONLY_NO_PRODUCTION_INFLUENCE",
            "summary": {},
            "races": [],
            **boundary,
        }

    def _present(rows: list, field: str) -> int:
        return sum(1 for runner in rows if float(runner.get(field) or 0) > 0)

    race_summaries = []
    for race in data.get("races") or []:
        runners = race.get("runners") or []

        race_summaries.append(
            {
                "race_id": race.get("race_id"),
                "course": race.get("course"),
                "off_time": race.get("off_time"),
                "race_name": race.get("race_name"),
                "runner_count": race.get("runner_count") or len(runners),
                "training_eligible_runners": race.get("training_eligible_runners") or 0,
                "mean_quality_score": race.get("mean_quality_score"),
                "pace_scenario": race.get("formfav_pace_scenario"),
                "speedmap_coverage": race.get("speedmap_coverage"),
                "feature_coverage": {
                    "form": _present(runners, "ff_form_present"),
                    "class_fit": _present(runners, "ff_class_fit_present"),
                    # A matched barrier row without a sample is not evidence. Newer packets
                    # carry ff_barrier_bias_sample_ok; older ones only had the matched flag.
                    "track_bias": _present(
                        runners,
                        "ff_barrier_bias_sample_ok"
                        if any("ff_barrier_bias_sample_ok" in rr for rr in runners)
                        else "ff_track_bias_present",
                    ),
                    "speed_map": _present(runners, "ff_speedmap_present"),
                },
            }
        )

    audit = data.get("enrichment_audit") or {}
    artifact_status = data.get("status") or "UNKNOWN"
    usable = (
        artifact_status == "SHADOW_ONLY_ENRICHED"
        and int(data.get("races_enriched") or 0) > 0
        and int(data.get("runners") or 0) > 0
    )
    return {
        "date": d,
        "status": "OK",
        "health_status": "PASS" if usable else "FAIL",
        "artifact_status": artifact_status,
        "feature_schema_version": data.get("feature_schema_version"),
        "trust_policy": "SHADOW_ONLY_NO_PRODUCTION_INFLUENCE",
        "source": source,
        "summary": {
            "races_primary": data.get("races_primary") or 0,
            "races_enriched": data.get("races_enriched") or 0,
            "runners": data.get("runners") or 0,
            "training_eligible_runners": data.get("training_eligible_runners") or 0,
            "identity_mismatches": data.get("identity_mismatches") or 0,
            "draw_conflicts": data.get("draw_conflicts") or 0,
            "mean_quality_score": data.get("mean_quality_score"),
            "coverage": data.get("coverage") or {},
            "track_bias_failures": audit.get("track_bias_calls_failed") or 0,
            "upstream_error_count": len(audit.get("errors") or []),
        },
        "races": race_summaries,
        **boundary,
    }


def _sb_rest_rows(path: str, timeout: int = 8) -> list[dict] | None:
    """Read-only Supabase REST GET for the world-day endpoints; None when unavailable."""
    url, key = resolve_supabase_url(), resolve_supabase_service_key()
    if not (url and key):
        return None
    req = urllib.request.Request(f"{url}/rest/v1/{path}", headers={"apikey": key, "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except Exception as exc:
        logger.warning("supabase read failed for %s: %s", path.split("?")[0], exc)
        return None


def _sb_rest_all(path: str, page: int = 1000, max_pages: int = 20) -> list[dict] | None:
    """Paged read: PostgREST caps a response at 1000 rows, and a truncated runner list would
    look like a missing field. None if any page fails, so callers fail closed."""
    out: list[dict] = []
    for i in range(max_pages):
        rows = _sb_rest_rows(f"{path}&limit={page}&offset={i * page}")
        if rows is None:
            return None
        out += rows
        if len(rows) < page:
            return out
    return None  # more than max_pages: do not pretend the list is complete


def _sb_rest_rows_paged(
    path: str,
    *,
    page_size: int = 1000,
    max_pages: int = 10,
) -> tuple[list[dict] | None, dict[str, int | str | bool]]:
    """Read every REST row within an explicit bound, never silently truncate.

    A failed page discards the partial result. If the configured bound is
    reached, one extra row is probed: presence means the read fails explicitly
    as ``MAX_PAGES_EXCEEDED`` instead of presenting partial truth.
    """
    rows: list[dict] = []
    separator = "&" if "?" in path else "?"
    for page in range(max_pages):
        batch = _sb_rest_rows(f"{path}{separator}limit={page_size}&offset={page * page_size}")
        if batch is None:
            return None, {
                "status": "READ_FAILED",
                "pages_read": page,
                "rows_read": len(rows),
                "truncated": False,
            }
        rows.extend(batch)
        if len(batch) < page_size:
            return rows, {
                "status": "OK",
                "pages_read": page + 1,
                "rows_read": len(rows),
                "truncated": False,
            }

    probe = _sb_rest_rows(f"{path}{separator}limit=1&offset={max_pages * page_size}")
    if probe is None:
        return None, {
            "status": "READ_FAILED",
            "pages_read": max_pages,
            "rows_read": len(rows),
            "truncated": False,
        }
    if probe:
        return None, {
            "status": "MAX_PAGES_EXCEEDED",
            "pages_read": max_pages,
            "rows_read": len(rows),
            "truncated": True,
        }
    return rows, {
        "status": "OK",
        "pages_read": max_pages,
        "rows_read": len(rows),
        "truncated": False,
    }


def _race_identities(d: str):
    """#189: verify every stored FormFav race of racing date ``d`` (clock, card, field, scratchings)."""
    from app.world_dashboard import build_identities

    races = _sb_rest_all(
        f"formfav_races?race_date=eq.{d}"
        "&select=provider_race_key,race_date,country,track,race_number,start_time,timezone,metadata,form_meta"
        "&order=provider_race_key.asc"
    )
    runners = _sb_rest_all(
        f"formfav_runner_form?provider_race_key=like.*%3A{d}%3A*"
        "&select=provider_race_key,runner_number,horse_name,scratched,updated_at"
        "&order=provider_race_key.asc,runner_number.asc"
    )
    return build_identities(races, runners)


@app.get("/api/world-day")
async def world_day(date: str = Query(default=None)):
    """End-of-day checklist and FormFav's own picks for the whole world.

    UK/IRE come from the Racing Post pipeline that VELO scores; every other
    country is FormFav only and shadow-only. Nothing here feeds Prime.
    """
    import datetime as _dt

    from app.world_dashboard import SHADOW_BOUNDARY, certify_formfav_picks, valid_date

    d = date or _dt.date.today().isoformat()
    if not valid_date(d):
        return JSONResponse({"error": "date must be YYYY-MM-DD"}, status_code=400)
    status = _sb_rest_rows(f"world_day_status?day=eq.{d}&limit=1")
    daily = _sb_rest_rows(f"formfav_sigma_daily?race_date=eq.{d}&order=country.asc,basis.asc")
    picks = _sb_rest_rows(f"formfav_race_picks?race_date=eq.{d}&order=start_time.asc&limit=1000")
    certified = certify_formfav_picks(picks or [], _race_identities(d))
    return {
        "date": d,
        "date_basis": "LOCAL_RACING_DATE",
        "available": status is not None,
        "status": (status or [None])[0],
        "by_country": daily or [],
        "formfav_picks": certified,
        "formfav_picks_blocked": sum(1 for p in certified if p.get("selection_label")),
        "picks_label": "FormFav's own model. Not a VELO selection.",
        **SHADOW_BOUNDARY,
    }


@app.get("/api/velo-vs-formfav")
async def velo_vs_formfav(date: str = Query(default=None)):
    """Per-race VELO top pick against FormFav's, with winners once results exist."""
    import datetime as _dt

    from app.world_dashboard import SHADOW_BOUNDARY, summarise_velo_vs_formfav, valid_date

    d = date or _dt.date.today().isoformat()
    if not valid_date(d):
        return JSONResponse({"error": "date must be YYYY-MM-DD"}, status_code=400)
    rows = _sb_rest_rows(f"velo_vs_formfav?race_date=eq.{d}&order=off_time.asc&limit=500")
    return {
        "date": d,
        "available": rows is not None,
        "summary": summarise_velo_vs_formfav(rows or []),
        "races": rows or [],
        **SHADOW_BOUNDARY,
    }


@app.get("/api/world-picks")
async def world_velo_picks(date: str = Query(default=None)):
    """VELO's own frozen World pick for every race outside GB/IE, beside FormFav's and the result.

    Read-only: the picks are the first-complete pre-off freeze in world_model_scorecards and are
    never rewritten here. They are price-blind where no market was captured.
    """
    import datetime as _dt

    from app.world_dashboard import SHADOW_BOUNDARY, valid_date, world_picks

    d = date or _dt.date.today().isoformat()
    if not valid_date(d):
        return JSONResponse({"error": "date must be YYYY-MM-DD"}, status_code=400)
    rows = _sb_rest_rows(
        f"world_velo_picks?race_date=eq.{d}&order=start_time.asc.nullslast,country.asc,race_number.asc&limit=600"
    )
    formfav = _sb_rest_rows(
        f"formfav_race_picks?race_date=eq.{d}"
        "&select=country,track,race_number,off_uk,pick1_name,pick1_number,pick1_win,confidence,captured_at&limit=1000"
    )
    shaped = world_picks(rows or [], formfav or [], identities=_race_identities(d))
    return {
        "date": d,
        "date_basis": "LOCAL_RACING_DATE",
        "available": rows is not None,
        "model": "existing_velo_prime_stack",
        "picks_label": "VELO's frozen pre-off World pick. Shadow only, not a tip, nothing staked.",
        "as_of": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
        **shaped,
        **SHADOW_BOUNDARY,
    }


@app.get("/api/rich-context")
async def rich_context(date: str = Query(default=None)):
    """Every model's top pick plus Rich Context evidence and fitted shadow ranks.

    The Rich Context challenger is a fitted, shadow-only model.  Its immutable packet evidence
    and its append-only scores are deliberately separate: this route must read both, otherwise
    the dashboard can falsely say the challenger is not fitted when it has already scored.
    Nothing returned here changes Prime.
    """
    import datetime as _dt

    from app.world_dashboard import (
        SHADOW_BOUNDARY,
        enriched_suggestions,
        model_scoreboard,
        race_grid,
        rich_context_challenger_overlay,
        rich_context_family_coverage,
        summarise_rich_context,
        valid_date,
    )

    d = date or _dt.date.today().isoformat()
    if not valid_date(d):
        return JSONResponse({"error": "date must be YYYY-MM-DD"}, status_code=400)
    coverage = _sb_rest_rows(
        f"rich_context_vs_prime?race_date=eq.{d}&limit=300"
        "&select=race_id,runners,history_before,history_now,spotlight_before,spotlight_now,"
        "formfav_now,packet_batches,latest_packet_at"
    )
    picks = _sb_rest_rows(
        f"wake_velo_model_picks?race_date=eq.{d}&order=off_minutes.asc.nullslast,race_id.asc&limit=2000"
    )
    # Ingested placings prove settlement but cannot certify when a model scored.
    # Use an exact race/model/horse match to the independently checked scorecard.
    performance_rows = _sb_rest_rows(
        f"canonical_model_scorecards?run_date=eq.{d}&rank=eq.1"
        "&truth_contract_version=eq.CANONICAL_TRUTH_V3_PREOFF"
        "&official_evaluation_eligible=eq.true&limit=1000"
        "&select=race_id,model_name,horse_id,result_position,win,settlement_status,"
        "subject_is_non_runner,official_evaluation_eligible,truth_contract_version"
    )
    from src.velo.learning.preoff_truth import governed_performance_row

    settled_by_pick = {
        (str(row["race_id"]), row["model_name"], str(row["horse_id"])): row
        for row in (performance_rows or [])
        if governed_performance_row(row)
    }
    for row in picks or []:
        proof = settled_by_pick.get((str(row.get("race_id")), row.get("model_name"), str(row.get("horse_id"))))
        row["preoff_result_verified"] = proof is not None
        if proof:
            row.update(result_position=proof["result_position"], win=proof["win"], result_source="governed_scorecard")
    picks_now = _sb_rest_rows(
        f"wake_velo_enriched_picks?race_date=eq.{d}&order=off_minutes.asc.nullslast,race_id.asc&limit=300"
    )
    runs = _sb_rest_rows(
        "pipeline_runs?service_name=eq.velo-prime-scoring"
        f"&source_date=eq.{d}&order=started_at.asc&limit=20"
        "&select=run_type,status,started_at,finished_at,races_processed,runners_processed,commit_sha"
    )
    # Legacy simple queries for family-coverage and date-truth panels
    scored = _sb_rest_rows(
        f"rich_context_challenger_scores?race_date=eq.{d}"
        "&select=race_id,horse_id,model_version,challenger_probability,challenger_rank,scored_at"
        "&order=challenger_rank.asc,scored_at.desc&limit=2000"
    )
    packets = _sb_rest_rows(
        f"rich_context_shadow_packets?race_date=eq.{d}&select=race_id,horse_id,family_coverage,"
        "eligible_for_future_fit,ineligibility_reasons,created_at&limit=2000"
    )
    # Do not turn a prior day's batch into an implied current-day result.  The
    # dashboard receives both the requested-date facts and the most-recent
    # persisted packet identity so an operator can see exactly why a date has
    # no card instead of being handed a stale fallback.
    latest_packets = _sb_rest_rows(
        "rich_context_shadow_packets?order=race_date.desc,created_at.desc&limit=1"
        "&select=race_date,created_at,race_id,horse_id"
    )
    latest_scores = _sb_rest_rows(
        "rich_context_challenger_scores?order=race_date.desc,scored_at.desc&limit=1"
        "&select=race_date,scored_at,model_version,race_id,horse_id"
    )
    factual_ablation, factual_ablation_source = _report_artifact(
        "formfav_factual_ablation",
        d,
        ROOT / "data" / "reports" / f"formfav_factual_ablation_{d.replace('-', '_')}.json",
    )
    artifact_metadata: dict[str, Any] = {}
    try:
        from src.velo.rich_context_challenger_scorer import load_artifact as _load_rich_context_artifact

        artifact = _load_rich_context_artifact()
        artifact_metadata = dict((artifact or {}).get("metadata") or {})
    except Exception:
        artifact_metadata = {}
    consumed_families = set(artifact_metadata.get("feature_families_used") or [])
    excluded_families = list(artifact_metadata.get("feature_families_excluded") or [])
    family_coverage = rich_context_family_coverage(
        packets or [],
        consumed_families=consumed_families,
        artifact_available=bool(artifact_metadata),
    )
    challenger_rows = _sb_rest_rows(
        f"prime_vs_challenger?race_date=eq.{d}&order=off_minutes.asc.nullslast,race_id.asc&limit=300"
        "&select=race_id,challenger_horse,challenger_prob,challenger_price,challenger_model"
    )
    challenger_picks = {
        str(row.get("race_id")): {
            "horse": row.get("challenger_horse"),
            "probability": row.get("challenger_prob"),
            "price": row.get("challenger_price"),
            "model_version": row.get("challenger_model"),
        }
        for row in (challenger_rows or [])
        if row.get("race_id") and row.get("challenger_horse")
    }
    scored_count = len(scored or [])
    eligible_for_future_fit = sum(1 for packet in (packets or []) if packet.get("eligible_for_future_fit") is True)
    packet_count = len(packets or [])
    requested_date_state = "PERSISTED_FOR_REQUESTED_DATE" if packet_count else "REQUESTED_DATE_DATA_NOT_AVAILABLE"
    try:
        from src.velo.rich_context_challenger_features_v3 import REQUIRED_FAMILIES as _V3_REQUIRED_FAMILIES
    except ImportError:
        _V3_REQUIRED_FAMILIES = ()  # v3 module not yet built; v3_complete_packets = 0

    v3_complete_packets = sum(
        1
        for packet in (packets or [])
        if isinstance(packet.get("family_coverage"), dict)
        and all(packet["family_coverage"].get(family) is True for family in _V3_REQUIRED_FAMILIES)
    )
    # Paged queries for exact-identity overlay (hash join, pagination audit trail)
    packets_paged, packet_page = _sb_rest_rows_paged(
        f"rich_context_shadow_packets?race_date=eq.{d}&select=race_id,horse_id,input_sha256&order=id.asc"
    )
    scores_paged, score_page = _sb_rest_rows_paged(
        f"rich_context_challenger_scores?race_date=eq.{d}&order=id.asc"
        "&select=race_id,horse_id,packet_input_sha256,model_version,challenger_probability,"
        "challenger_rank,production_influence,paper_sim_only,scored_at"
    )
    race_ids = sorted(
        {
            str(row.get("race_id"))
            for row in (packets_paged or [])
            if row.get("race_id") and re.fullmatch(r"[A-Za-z0-9_-]+", str(row.get("race_id")))
        }
    )
    runner_rows, runner_page = (
        _sb_rest_rows_paged(
            "runners?race_id=in.(" + ",".join(race_ids) + ")&select=race_id,horse_id,horse_name,created_at&order=id.asc"
        )
        if race_ids
        else ([], {"status": "NOT_REQUESTED", "pages_read": 0, "rows_read": 0, "truncated": False})
    )
    challenger = rich_context_challenger_overlay(
        packets_paged,
        scores_paged,
        runner_rows,
        packet_read_status=str(packet_page["status"]),
        score_read_status=str(score_page["status"]),
        runner_read_status=str(runner_page["status"]),
    )
    return {
        "date": d,
        "date_truth": {
            "requested_date": d,
            "requested_date_state": requested_date_state,
            "persisted_packet_count": packet_count,
            "persisted_score_count": scored_count,
            "requested_packet_first_at": min(
                (str(p.get("created_at")) for p in (packets or []) if p.get("created_at")), default=None
            ),
            "requested_packet_latest_at": max(
                (str(p.get("created_at")) for p in (packets or []) if p.get("created_at")), default=None
            ),
            "latest_persisted_packet": (latest_packets or [None])[0],
            "latest_persisted_score": (latest_scores or [None])[0],
            "stale_fallback_used": False,
            "note": (
                "No prior-day packet or score is substituted for the requested date."
                if not packet_count
                else "Packet and score timestamps are independent facts; a packet is not a fitted score."
            ),
        },
        "available": bool(picks or coverage or picks_now or scored or challenger_rows or packets),
        "rich_context_status": challenger["status"],
        "rich_context_ranks_anything": bool(challenger["selections"]),
        "rich_context_scored_runners": scored_count,
        "rich_context_challenger": challenger,
        "rich_context_pagination": {
            "packets": packet_page,
            "scores": score_page,
            "runner_labels": runner_page,
        },
        "eligible_for_future_fit": eligible_for_future_fit,
        "v3_complete_packets": v3_complete_packets,
        "challenger_picks": challenger_picks,
        "family_coverage": family_coverage,
        "active_challenger_model": artifact_metadata.get("model_version"),
        "active_challenger_feature_families": sorted(consumed_families),
        "active_challenger_excluded_families": excluded_families,
        "fully_enriched_velo_status": (
            "SHADOW_SCORED_WITH_DECLARED_FAMILIES"
            if scored_count and not excluded_families
            else "NOT_FITTED_FOR_ALL_CAPTURED_FACTUAL_FAMILIES"
        ),
        "feature_consumption_contract": {
            "consumed_families": sorted(consumed_families),
            "excluded_families": excluded_families,
            "excluded_reason": artifact_metadata.get("feature_families_excluded_reason"),
            "production_influence": False,
            "paper_sim_only": True,
            "provider_predictions_consumed": False,
        },
        "formfav_factual_ablation": factual_ablation,
        "formfav_factual_ablation_source": factual_ablation_source,
        "suggestions": enriched_suggestions(picks_now or []),
        "evidence": summarise_rich_context(coverage or []),
        "models": model_scoreboard(picks or []),
        "races": race_grid(picks or []),
        "scoring_runs": runs or [],
        **SHADOW_BOUNDARY,
    }


@app.get("/api/arrival-snapshot")
async def arrival_snapshot(date: str = Query(default=None)):
    """Read-only Horse Arrival Snapshot evidence for the production dashboard.

    Capture, temporal eligibility and model consumption are deliberately
    separate facts. This route only reads append-only factual evidence and
    cannot influence Prime production scoring.
    """
    import datetime as _dt

    d = date or _dt.date.today().isoformat()
    try:
        _dt.date.fromisoformat(d)
    except ValueError:
        return JSONResponse({"error": "date must be YYYY-MM-DD"}, status_code=400)

    rows = _sb_rest_rows(
        f"rp_arrival_snapshot_facts?race_date=eq.{d}"
        "&select=race_id,horse_id,horse_name,captured_at,off_time_utc,captured_before_off,"
        "identity_eligible,has_spotlight_text,has_diomed_text,feature_families,family_counts,"
        "factual_spans,rejected_spans,training_eligible,ineligibility_reasons,"
        "source_capture_provenance,source_url,source_html_sha256"
        "&order=race_id.asc,horse_name.asc&limit=3000"
    )
    if rows is None:
        return {"date": d, "available": False, "state": "UNAVAILABLE", "runners": []}

    def _json(value: Any, fallback: Any) -> Any:
        if isinstance(value, str):
            try:
                return json.loads(value)
            except (TypeError, ValueError):
                return fallback
        return value if value is not None else fallback

    shaped: list[dict[str, Any]] = []
    for row in rows:
        factual_spans = _json(row.get("factual_spans"), [])
        rejected_spans = _json(row.get("rejected_spans"), [])
        families = _json(row.get("feature_families"), [])
        reasons = _json(row.get("ineligibility_reasons"), [])
        eligible = bool(row.get("training_eligible"))
        has_text = bool(row.get("has_spotlight_text") or row.get("has_diomed_text"))
        state = "CAPTURED_NOT_CONSUMED" if eligible else ("PARTIAL" if has_text else "MISSING")
        shaped.append(
            {
                **row,
                "factual_spans": factual_spans,
                "rejected_spans": rejected_spans,
                "feature_families": families,
                "ineligibility_reasons": reasons,
                "state": state,
                "active_model_consumes_snapshot": False,
                "production_prime_consumed": False,
            }
        )

    total = len(shaped)
    eligible = sum(1 for row in shaped if row["state"] == "CAPTURED_NOT_CONSUMED")
    with_text = sum(1 for row in shaped if row.get("has_spotlight_text") or row.get("has_diomed_text"))
    return {
        "date": d,
        "available": True,
        "state": "CAPTURED_NOT_CONSUMED" if eligible else ("NO_ELIGIBLE_FACTS" if total else "NO_DATA"),
        "summary": {
            "runners": total,
            "with_source_text": with_text,
            "training_eligible": eligible,
            "active_model_consumes_snapshot": False,
        },
        "note": "Factual RP arrival evidence is stored separately. No active fitted model declares this family consumed; Prime remains unchanged.",
        "runners": shaped,
    }


@app.get("/api/horse-history-shadow")
async def horse_history_shadow_route(date: str = Query(default=None)):
    """Horse-history candidate SHADOW for one day. Read-only. Nothing here is a tip or a live pick.

    Returns the candidate's probability per runner (ranked within each race) and the run status.
    """
    import datetime as _dt

    d = date or _dt.date.today().isoformat()
    try:
        _dt.date.fromisoformat(d)
    except ValueError:
        return JSONResponse({"error": "date must be YYYY-MM-DD"}, status_code=400)
    rows = _sb_rest_rows(f"horse_history_shadow?run_date=eq.{d}&order=race_id.asc,rank_in_race.asc&limit=2000")
    run = [r for r in (rows or []) if r.get("race_id") == "__run__"]
    runners = [r for r in (rows or []) if r.get("race_id") != "__run__"]
    races: dict[str, list] = {}
    for r in runners:
        races.setdefault(r["race_id"], []).append(
            {
                "horse": r.get("horse"),
                "prob": r.get("prob"),
                "rank": r.get("rank_in_race"),
                "history_known": r.get("history_known"),
                "runs_prior": r.get("runs_prior"),
            }
        )
    known = sum(1 for r in runners if r.get("history_known"))
    return {
        "date": d,
        "available": rows is not None,
        "run_status": run[0].get("status") if run else None,
        "summary": {"runners": len(runners), "with_history": known, "races": len(races)},
        "races": [{"race_id": k, "runners": v} for k, v in races.items()],
        "label": "Shadow only. Horse-history candidate, NOT_PROMOTED. Changes nothing Prime reads. Not a tip.",
        "as_of": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
    }


@app.get("/api/prime-vs-challenger")
async def prime_vs_challenger_route(date: str = Query(default=None)):
    """Prime's top pick beside the Rich Context challenger's top pick, race by race, with results.

    Read-only. The challenger is a shadow model: it picks nothing Prime reads, and nothing here is a tip.
    """
    import datetime as _dt

    from app.world_dashboard import SHADOW_BOUNDARY, prime_vs_challenger, valid_date

    d = date or _dt.date.today().isoformat()
    if not valid_date(d):
        return JSONResponse({"error": "date must be YYYY-MM-DD"}, status_code=400)
    rows = _sb_rest_rows(f"prime_vs_challenger?race_date=eq.{d}&order=off_minutes.asc.nullslast,race_id.asc&limit=300")
    shaped = prime_vs_challenger(rows or [])
    return {
        "date": d,
        "available": rows is not None,
        "has_scores": bool(rows),
        "challenger_model": (rows or [{}])[0].get("challenger_model") if rows else None,
        "label": "Shadow only. The challenger changes nothing Prime reads. Not a tip, nothing staked.",
        "as_of": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
        "summary": {k: v for k, v in shaped.items() if k != "races_detail"},
        "races": shaped["races_detail"],
        **SHADOW_BOUNDARY,
    }


@app.get("/api/llm-brief")
async def llm_brief(date: str = Query(default=None), mode: str = Query(default=None)):
    """LLM intel brief (2026-07-29, DeepSeek v4 pro via OpenRouter).
    ARCHIVE_CONTEXT_ONLY. mode=suggestions|eod; omitted mode returns eod when
    available (post-race truth beats pre-race guesses), else suggestions."""
    import datetime as _dt

    d = date or _dt.date.today().isoformat()
    tag = d.replace("-", "_")
    reports = pathlib.Path(__file__).parent.parent / "data" / "reports"
    modes = [mode] if mode in ("suggestions", "eod") else ["eod", "suggestions"]
    for m in modes:
        data, source = _report_artifact(f"llm_brief_{m}", d, reports / f"llm_brief_{m}_{tag}.json")
        if data is not None:
            return {
                "date": d,
                "status": "OK",
                "mode": m,
                "model": data.get("model"),
                "generated_at": data.get("generated_at"),
                "trust_policy": data.get("trust_policy"),
                "brief_markdown": data.get("brief_markdown"),
                "source": source,
            }
    return {"date": d, "status": "NOT_RUN", "mode": mode, "brief_markdown": None}


@app.get("/api/old-velo-verdicts")
async def old_velo_verdicts(date: str = Query(default=None)):
    """Old VELO lane for the dashboard: top pick per race from the day's
    local verdict backup. Frontend contract = MOCK_DATA shape in index.html
    (route was missing — frontend shipped 2026-06-08 ahead of backend)."""
    import datetime as _dt

    d = date or _dt.date.today().isoformat()
    path = pathlib.Path(__file__).parent.parent / "data" / f"velo_prime_verdicts_{d.replace('-', '_')}.json"
    races, source = _report_artifact("velo_prime_verdicts", d, path)
    if races is None:
        return {"meta": {"requested_date": d, "record_count": 0, "source": "missing"}, "verdicts": []}
    races = races if isinstance(races, list) else races.get("races", [])
    verdicts = []
    for r in races:
        top = r.get("top") or {}
        verdicts.append(
            {
                "race_id": str(r.get("race_id", "")),
                "course": r.get("course", ""),
                "off_time": r.get("off_time", ""),
                "horse": top.get("horse", ""),
                "tier": r.get("tier", ""),
                "decision_tier": r.get("tier", ""),
                "confidence_level": top.get("confidence_level") or "low",
                "velo_prime_prob": top.get("velo_prime_prob"),
                "prob_gap": top.get("prob_gap") or 0.0,
                "market_deception_score": top.get("market_deception_score"),
                "assigned_product": top.get("assigned_product"),
                "router_reasons": top.get("router_reasons") or [],
                "execution_allowed": top.get("execution_allowed"),
                "place_prob": top.get("place_prob"),
                "longshot_prob": top.get("longshot_prob"),
                "archetype_label": top.get("race_archetype") or "",
            }
        )
    return {
        "meta": {
            "requested_date": d,
            "loaded_date": d,
            "source": "local_json" if source == "local_file" else source,
            "record_count": len(verdicts),
            "date_mismatch": False,
        },
        "verdicts": verdicts,
    }


def _prediction_rows_from_analysis(value: object) -> list[dict]:
    """Return runner predictions from either persisted analysis shape.

    Older verdict artifacts stored ``full_analysis`` directly as a list; the
    current writer stores an object with a ``predictions`` list plus
    governance/plot metadata. Dashboard consumers must support both shapes so
    a valid verdict is never presented as an empty one-runner card.
    """
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if isinstance(value, dict):
        rows = value.get("predictions") or []
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
    return []


@app.get("/api/governed-card")
async def governed_card(date: str = Query(default=None), allow_fallback: bool = Query(default=False)):
    """
    Return governed card for a given date.

    Primary source: local velo_prime_verdicts_YYYY_MM_DD.json (has course/horse/off_time).
    Governance overlay: velo_verdicts Supabase table (assigned_product, router_reasons,
    execution_allowed) — merged by race_id where available.
    Falls back gracefully when either source is missing.
    """
    import csv as _csv
    import json as _json
    import subprocess as _sp

    # Date resolution — try today in UTC, fall back to most recent local file
    target_date = date or utc_now().strftime("%Y-%m-%d")
    date_tag = target_date.replace("-", "_")
    root = pathlib.Path(__file__).parent.parent

    def _norm_name(value: str) -> str:
        return (value or "").upper().split("(")[0].strip()

    def _norm_time(value: str) -> str:
        return (value or "").replace(".", ":").strip()

    def _norm_course(value: str) -> str:
        return (value or "").upper().split("(")[0].strip()

    def _load_local_racecard_meta(date_value: str) -> dict[str, dict]:
        """
        Best-effort local metadata fallback for same-day dashboard rendering.

        Some exact-date Supabase verdict rows are flat and omit course/off_time.
        When that happens, resolve by unique horse name from local merged RP cards.
        """
        meta_by_horse: dict[str, dict] = {}
        duplicate_names: set[str] = set()
        for path in sorted((root / "data" / "racecard_merged").glob(f"*{date_value}*.json")):
            try:
                payload = _json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            venue = payload.get("venue") or path.stem.split("_")[1] if isinstance(payload, dict) else ""
            races = payload.get("races") if isinstance(payload, dict) else None
            if not isinstance(races, dict):
                continue
            for race_time, race_blob in races.items():
                if not isinstance(race_blob, dict):
                    continue
                # Keep race titles honest: RP race_info is distance/class metadata,
                # not a true race name, so do not surface it as the dashboard title.
                race_name = race_blob.get("race_name") or ""
                for horse in race_blob.get("horses") or []:
                    if not isinstance(horse, dict):
                        continue
                    horse_name = horse.get("horse_name") or horse.get("horse") or ""
                    key = _norm_name(horse_name)
                    if not key:
                        continue
                    candidate = {
                        "course": horse.get("course") or venue,
                        "off_time": horse.get("race_time") or race_time,
                        "race_name": race_name,
                        "trainer": horse.get("trainer") or "",
                        "jockey": horse.get("jockey") or "",
                    }
                    if key in meta_by_horse:
                        duplicate_names.add(key)
                    else:
                        meta_by_horse[key] = candidate
        for key in duplicate_names:
            meta_by_horse.pop(key, None)
        return meta_by_horse

    cashrun_path = root / "data" / f"cashrun_report_{date_tag}.csv"
    cashrun_rows: list[dict] = []
    cashrun_by_key: dict[tuple[str, str, str], dict] = {}
    cashrun_by_horse: dict[str, dict] = {}
    cashrun_duplicate_horses: set[str] = set()
    cashrun_loaded_date = None
    cashrun_status = "MISSING"
    cashrun_counts = {
        "ready": 0,
        "watch": 0,
        "weak": 0,
        "suppress": 0,
    }
    if cashrun_path.exists():
        try:
            with cashrun_path.open("r", encoding="utf-8") as f:
                reader = _csv.DictReader(f)
                cashrun_rows = list(reader)
            cashrun_loaded_date = target_date
            cashrun_status = "PRESENT"
            for row in cashrun_rows:
                key = (
                    _norm_course(row.get("course", "")),
                    _norm_time(row.get("off_time", "")),
                    _norm_name(row.get("horse", "")),
                )
                if all(key):
                    cashrun_by_key[key] = row
                horse_key = _norm_name(row.get("horse", ""))
                if horse_key:
                    if horse_key in cashrun_by_horse:
                        cashrun_duplicate_horses.add(horse_key)
                    else:
                        cashrun_by_horse[horse_key] = row
                klass = (row.get("cashrun_class") or "").upper()
                if klass == "CASHRUN_READY":
                    cashrun_counts["ready"] += 1
                elif klass == "CASHRUN_WATCH":
                    cashrun_counts["watch"] += 1
                elif klass == "WEAK_SIGNAL":
                    cashrun_counts["weak"] += 1
                elif klass == "SUPPRESS":
                    cashrun_counts["suppress"] += 1
        except Exception as e:
            logger.warning("Could not read cashrun report %s: %s", cashrun_path, e)
            cashrun_status = "ERROR"
            cashrun_rows = []
            cashrun_by_key = {}
            cashrun_by_horse = {}
    for horse_key in cashrun_duplicate_horses:
        cashrun_by_horse.pop(horse_key, None)

    # ── Source 1: local verdict JSON ─────────────────────────────────────────
    verdict_path = root / "data" / f"velo_prime_verdicts_{date_tag}.json"
    # Sync from Supabase when local file is missing.
    # For today: also sync when the local file lacks pipeline-format fields
    # (course/off_time/top) — i.e. it only contains flat Supabase rows from a
    # previous sync, not a full local pipeline run. This picks up intraday
    # rescores without overwriting a rich pipeline file with flat Supabase data.
    _is_today = date_tag == utc_now().strftime("%Y_%m_%d")
    _needs_sync = not verdict_path.exists()
    if not _needs_sync and _is_today and verdict_path.exists():
        try:
            import json as _json_check

            _sample = _json_check.loads(verdict_path.read_text(encoding="utf-8"))
            _rows_sample = (
                _sample if isinstance(_sample, list) else _sample.get("verdicts") or _sample.get("rows") or []
            )
            # Only re-sync if the existing file is flat Supabase format (no course/top fields).
            if _rows_sample and not any(r.get("course") or r.get("top") for r in _rows_sample[:3]):
                _needs_sync = True
        except Exception:
            _needs_sync = True
    if _needs_sync:
        try:
            from scripts.ops.sync_verdicts_from_supabase import (
                sync_local_verdict_archive as _sync_local_verdict_archive,
            )

            sync_result = _sync_local_verdict_archive(target_date)
            if sync_result.get("status") == "LOCAL_HYDRATED":
                logger.info("Hydrated local verdict archive for %s via Supabase sync", target_date)
        except Exception as e:
            logger.warning("Local verdict archive hydration failed for %s: %s", target_date, e)

    # Never cross-date fallback to a different local verdict file.
    source_label = "local_json_exact"
    loaded_date = target_date

    raw_verdicts = []
    if verdict_path and verdict_path.exists():
        try:
            payload = _json.loads(verdict_path.read_text())
            if isinstance(payload, dict):
                raw_verdicts = payload.get("verdicts") or payload.get("rows") or []
            elif isinstance(payload, list):
                raw_verdicts = payload
            else:
                raw_verdicts = []
        except Exception as e:
            logger.warning("Could not read verdict file %s: %s", verdict_path, e)

    # ── Source 2: Supabase governance overlay ────────────────────────────────
    gov_by_race: dict = {}
    race_counts_by_id: dict[str, int] = {}
    sb_verdict_rows: list[dict] = []
    sb_url = resolve_supabase_url()
    sb_key = resolve_supabase_service_key()
    db = None
    if sb_url and sb_key:
        try:
            from supabase import create_client as _sb_create

            db = _sb_create(sb_url, sb_key)

            # Shared, bug-fixed loader -- see src/velo/verdict_loader.py for
            # why this can't be a hand-rolled generated_at query. Prefer the
            # race_ids already loaded from the local verdict file (reliable
            # regardless of when scoring actually happened) over letting the
            # loader re-derive from the racecard cache.
            from src.velo.verdict_loader import load_verdicts as _shared_load_verdicts

            _known_race_ids = [v.get("race_id") for v in raw_verdicts if v.get("race_id")]
            _select_cols = (
                "race_id, generated_at, decision_tier, velo_prime_prob, "
                "market_deception_score, improvement_score, place_prob, "
                "execution_allowed, assigned_product, router_reasons, full_analysis"
            )
            sb_verdict_rows, _ = _shared_load_verdicts(
                target_date,
                select=_select_cols,
                race_ids=_known_race_ids or None,
                local_fallback=False,
            )
            for row in sb_verdict_rows:
                gov_by_race[row["race_id"]] = row
                # Extract No-RPR top pick from full_analysis.predictions
                _fa = row.get("full_analysis") or {}
                _preds = _fa.get("predictions", []) if isinstance(_fa, dict) else []
                if _preds:
                    _best = max(_preds, key=lambda p: float(p.get("sqpe_no_rpr_shadow_prob") or 0))
                    gov_by_race[row["race_id"]]["no_rpr_top_horse"] = _best.get("horse") or ""
                    gov_by_race[row["race_id"]]["no_rpr_top_prob"] = float(_best.get("sqpe_no_rpr_shadow_prob") or 0)
        except Exception as e:
            logger.warning("Supabase query failed: %s", e)

    # Authoritative declared field size belongs to the canonical races table.
    # Do not infer it from verdict rows (one per race) or from distinct model
    # selections (which omit horses that no lane ranked first).
    if db is not None:
        try:
            race_rows = db.table("races").select("race_id,runners_count").eq("date", target_date).execute().data or []
            for row in race_rows:
                rid = str(row.get("race_id") or "")
                count = int(row.get("runners_count") or 0)
                if rid and count > 0:
                    race_counts_by_id[rid] = count
        except Exception as e:
            logger.warning("Supabase race-count query failed: %s", e)

    if (not raw_verdicts or loaded_date != target_date) and sb_verdict_rows:
        raw_verdicts = sb_verdict_rows
        loaded_date = target_date
        source_label = "supabase_verdicts_exact"

    fallback_date = None
    fallback_path = None
    if not raw_verdicts:
        candidates = sorted(root.glob("data/velo_prime_verdicts_*.json"), reverse=True)
        fallback_path = candidates[0] if candidates else None
        if fallback_path:
            fallback_date = fallback_path.stem.replace("velo_prime_verdicts_", "").replace("_", "-")

    if not raw_verdicts and allow_fallback and fallback_path:
        try:
            fallback_payload = _json.loads(fallback_path.read_text())
            if isinstance(fallback_payload, dict):
                raw_verdicts = fallback_payload.get("verdicts") or fallback_payload.get("rows") or []
            elif isinstance(fallback_payload, list):
                raw_verdicts = fallback_payload
            else:
                raw_verdicts = []
            loaded_date = fallback_date or target_date
            source_label = "local_json_fallback"
        except Exception as e:
            logger.warning("Could not read fallback verdict file %s: %s", fallback_path, e)

    sidecar_loaded_date = None
    sidecar_status = "MISSING"
    sidecar_date_match = False
    sidecar_metadata_coverage = 0.0
    # Build numeric RP race_id → velo race_id map for this date.
    # NB and Tri-Lane reports use numeric race IDs; verdicts use rp_CRS_YYYYMMDD_H.MM.
    _COURSE_ABBR_GC = {
        "Curragh": "CUR",
        "Uttoxeter": "UTT",
        "Cartmel": "CRT",
        "Wolverhampton": "WOL",
        "Wolverhampton (AW)": "WOL",
        "Kempton": "KEM",
        "Kempton (AW)": "KEM",
        "Chelmsford": "CHE",
        "Chelmsford City": "CHE",
        "Lingfield": "LIN",
        "Lingfield (AW)": "LIN",
        "Southwell": "SOW",
        "Southwell (AW)": "SOW",
        "Newcastle": "NCS",
        "Newcastle (AW)": "NCS",
        "Dundalk": "DUN",
        "Dundalk (AW)": "DUN",
        "Chester": "CHS",
        "Chepstow": "CHP",
        "Windsor": "WIN",
        "Newmarket": "NMK",
        "Ascot": "ASC",
        "Goodwood": "GOO",
        "York": "YOR",
        "Haydock": "HAY",
        "Sandown": "SAN",
        "Nottingham": "NOT",
        "Leicester": "LEI",
        "Salisbury": "SAL",
        "Thirsk": "THI",
        "Beverley": "BEV",
        "Ripon": "RIP",
        "Epsom": "EPS",
        "Brighton": "BRI",
        "Yarmouth": "YAR",
        "Naas": "NAA",
        "Leopardstown": "LEO",
        "Navan": "NAV",
        "Galway": "GAL",
        "Cork": "COR",
        "Tipperary": "TIP",
        "Punchestown": "PUN",
        "Fairyhouse": "FAI",
        "Gowran": "GOW",
        "Bangor": "BAN",
        "Catterick": "CAT",
        "Cheltenham": "CHE",
        "Exeter": "EXE",
        "Ffos Las": "FFO",
        "Hereford": "HER",
        "Huntingdon": "HUN",
        "Kelso": "KEL",
        "Ludlow": "LUD",
        "Market Rasen": "MAR",
        "Musselburgh": "MUS",
        "Perth": "PER",
        "Plumpton": "PLU",
        "Sedgefield": "SED",
        "Stratford": "STR",
        "Taunton": "TAU",
        "Warwick": "WAR",
        "Wetherby": "WET",
        "Wincanton": "WIN",
        "Worcester": "WOR",
        "Downpatrick": "DPT",
        "Killarney": "KLN",
    }
    _gc_num_to_velo: dict[str, str] = {}
    _parsed_root_gc = root / "data" / "racing_post_account_parsed"
    _inj_glob_gc = sorted(
        list(_parsed_root_gc.glob(f"*{target_date}*/racecard_injection.json"))
        + list(_parsed_root_gc.glob(f"*{date_tag}*/racecard_injection.json"))
    )
    if _inj_glob_gc:
        try:
            _inj_gc = _json.loads(_inj_glob_gc[-1].read_text(encoding="utf-8"))
            for _r in _inj_gc.get("races", []):
                _num = str(_r.get("race_id", ""))
                _crs = _COURSE_ABBR_GC.get(_r.get("course", ""), (_r.get("course", "") or "???")[:3].upper())
                _off = _r.get("off_time", "")
                if ":" in _off:
                    _h, _m = map(int, _off.split(":"))
                    if _h >= 13:
                        _h -= 12
                    _dot = f"{_h}.{_m:02d}"
                else:
                    _dot = _off
                _gc_num_to_velo[_num] = f"rp_{_crs}_{date_tag.replace('_', '')}_{_dot}"
        except Exception:
            pass
    # Fallback: pre-exported race ID map in data/reports/ (committed to git, available on Railway)
    if not _gc_num_to_velo:
        _rid_map_path = root / "data" / "reports" / f"race_id_map_{date_tag}.json"
        if _rid_map_path.exists():
            try:
                _rid_map = _json.loads(_rid_map_path.read_text(encoding="utf-8"))
                _gc_num_to_velo.update(_rid_map.get("num_to_velo", {}))
            except Exception:
                pass

    new_build_by_race: dict[str, dict] = {}
    new_build_path = root / "data" / "new_build" / "reports" / f"two_lane_readiness_{date_tag}.json"
    # Fallback: pre-exported copy in data/reports/ (committed to git, available on Railway)
    if not new_build_path.exists():
        new_build_path = root / "data" / "reports" / f"two_lane_readiness_{date_tag}.json"
    if new_build_path.exists():
        try:
            new_build_payload = _json.loads(new_build_path.read_text(encoding="utf-8"))
            if new_build_payload.get("overall_status") == "READY":
                for card in new_build_payload.get("race_day_scorecards") or []:
                    _num = str(card.get("race_id", ""))
                    _vrid = _gc_num_to_velo.get(_num, _num)
                    new_build_by_race[_vrid] = card
                    new_build_by_race[_num] = card  # always index by numeric RP race_id too
        except Exception as e:
            logger.warning("Could not read New Build readiness file %s: %s", new_build_path, e)

    shadow_by_race: dict[str, dict] = {}
    shadow_path = root / "data" / "reports" / f"radical_shadow_{date_tag}.json"
    shadow_payload, _shadow_source = _report_artifact("radical_shadow", target_date, shadow_path)
    if shadow_payload is not None:
        try:
            shadow_by_race = {
                str(row.get("race_id")): row for row in shadow_payload.get("decisions") or [] if row.get("race_id")
            }
        except Exception as e:
            logger.warning("Could not read Shadow VELO file %s: %s", shadow_path, e)

    tri_lane_by_race: dict[str, dict] = {}
    tri_lane_path = root / "data" / "reports" / f"tri_lane_stress_test_{date_tag}_v2.json"
    tri_lane_payload, _tri_lane_source = _report_artifact("tri_lane_stress_test_v2", target_date, tri_lane_path)
    if tri_lane_payload is not None:
        try:
            for row in tri_lane_payload.get("races") or []:
                _num = str(row.get("race_id", ""))
                _vrid = _gc_num_to_velo.get(_num, _num)
                tri_lane_by_race[_vrid] = row
                tri_lane_by_race[_num] = row  # always index by numeric RP race_id too
        except Exception as e:
            logger.warning("Could not read Tri-Lane stress test file %s: %s", tri_lane_path, e)

    tri_review_by_race: dict[str, dict] = {}
    tri_review_path = root / "data" / "reports" / f"tri_lane_agent_review_{date_tag}_v2.json"
    tri_review_payload, _tri_review_source = _report_artifact("tri_lane_agent_review_v2", target_date, tri_review_path)
    if tri_review_payload is not None:
        try:
            tri_review_by_race = {
                str(row.get("race_id")): row
                for row in tri_review_payload.get("review_cards") or []
                if row.get("race_id")
            }
        except Exception as e:
            logger.warning("Could not read Tri-Lane agent review file %s: %s", tri_review_path, e)

    deep_agent_by_race: dict[str, dict] = {}
    deep_agent_path = root / "data" / "reports" / f"deep_race_agent_v1_{date_tag}_v2.json"
    deep_agent_payload, _deep_agent_source = _report_artifact("deep_race_agent_v1_v2", target_date, deep_agent_path)
    if deep_agent_payload is not None:
        try:
            deep_agent_by_race = {
                str(row.get("race_id")): row
                for row in deep_agent_payload.get("agent_cards") or []
                if row.get("race_id")
            }
        except Exception as e:
            logger.warning("Could not read Deep Race Agent file %s: %s", deep_agent_path, e)

    course_master_by_key: dict[str, dict] = {}
    course_master_path = root / "data" / "reports" / f"course_master_{date_tag}.json"
    course_master_payload, _course_master_source = _report_artifact("course_master", target_date, course_master_path)
    if course_master_payload is not None:
        try:
            course_master_by_key = course_master_payload.get("courses") or {}
        except Exception as e:
            logger.warning("Could not read Course Master file %s: %s", course_master_path, e)

    sidecar_path = root / "app" / "static" / "dashboard" / "sidecar_stack_latest.json"
    # On Railway the static file is a deploy-time git copy (2026-07-25 on 2026-10-15), so the
    # per-horse sidecar join silently missed every day. Prefer the persisted artifact for the
    # requested date, as the /sidecar_stack_latest.json route already does.
    sidecar_payload, _sidecar_source = _report_artifact("sidecar_stack", target_date, sidecar_path)
    if sidecar_payload is not None:
        try:
            sidecar_loaded_date = sidecar_payload.get("date")
            sidecar_status = sidecar_payload.get("status", "UNKNOWN")
            sidecar_date_match = sidecar_loaded_date == target_date
            seen = set()
            rows = []
            for stack_rows in (sidecar_payload.get("stacks") or {}).values():
                for row in stack_rows or []:
                    key = (row.get("race_id"), row.get("horse_id") or row.get("horse"))
                    if key in seen:
                        continue
                    seen.add(key)
                    rows.append(row)
            if rows:
                complete = sum(1 for row in rows if row.get("metadata_complete"))
                sidecar_metadata_coverage = round(complete / len(rows), 4)
        except Exception as e:
            logger.warning("Could not read sidecar stack file %s: %s", sidecar_path, e)

    if not raw_verdicts:
        return {
            "meta": {
                "status": "FAIL_DATE_MISMATCH",
                "requested_date": target_date,
                "loaded_date": fallback_date,
                "source": None,
                "message": "Requested date data not available. Refusing stale fallback.",
                "allow_fallback": allow_fallback,
                "date_match": False,
                "stale_data_blocked": True,
                "governed_card_loaded_date": None,
                "governed_card_status": "FAIL_DATE_MISMATCH",
                "sidecar_loaded_date": sidecar_loaded_date,
                "sidecar_status": sidecar_status,
                "sidecar_date_match": sidecar_date_match,
                "cashrun_loaded_date": cashrun_loaded_date,
                "cashrun_status": cashrun_status,
                "cashrun_counts": cashrun_counts,
                "metadata_coverage": sidecar_metadata_coverage,
                "record_count": 0,
                "gov_overlay": len(gov_by_race) > 0,
                "exact_date_file_present": verdict_path.exists(),
            },
            "cashrun": {
                "status": cashrun_status,
                "loaded_date": cashrun_loaded_date,
                "counts": cashrun_counts,
                "rows": cashrun_rows,
            },
            "verdicts": [],
        }

    # ── Merge & shape verdicts ────────────────────────────────────────────────
    verdict_map = {}
    for row in raw_verdicts:
        rid = row.get("race_id", "")
        if not rid:
            continue
        verdict_map[rid] = _prediction_rows_from_analysis(row.get("full_analysis"))

    meta_map = {}
    if raw_verdicts and db:
        try:
            from src.velo.race_metadata_resolver import RaceMetadataResolver

            resolver = RaceMetadataResolver(date=target_date, sb_client=db)
            race_ids = [row.get("race_id", "") for row in raw_verdicts if row.get("race_id")]
            meta_map = resolver.resolve_batch(race_ids, verdict_map)
        except Exception as e:
            logger.warning("Race metadata resolver failed: %s", e)
    local_meta_by_horse = _load_local_racecard_meta(target_date)

    router = None
    try:
        from src.velo.product_router import ProductRouter

        router = ProductRouter()
    except Exception as e:
        logger.warning("Product router display fallback unavailable: %s", e)

    def _safe_float(value, default: float = 0.0) -> float:
        try:
            return float(value)
        except Exception:
            return default

    def _derive_prob_gap(row_prob: float, analysis: list) -> float:
        if isinstance(analysis, list):
            probs = sorted(
                [
                    _safe_float(item.get("velo_prime_prob"))
                    for item in analysis
                    if isinstance(item, dict) and item.get("velo_prime_prob") is not None
                ],
                reverse=True,
            )
            if len(probs) >= 2:
                return max(probs[0] - probs[1], 0.0)
            if len(probs) == 1:
                return probs[0]
        return row_prob

    def _derive_fav_sp(analysis: list) -> float:
        if not isinstance(analysis, list):
            return 0.0
        sp_vals = sorted(
            [
                _safe_float(
                    item.get("sp_dec") or item.get("sp_decimal") or item.get("market_odds"),
                    0.0,
                )
                for item in analysis
                if isinstance(item, dict)
            ]
        )
        return next((val for val in sp_vals if val > 0), 0.0)

    def _operator_read_profile(tier: str, prob: float) -> tuple[str, list[str]]:
        flags: list[str] = []
        if tier != "A":
            flags.append("NON_A_TIER")
        if prob < 0.30:
            flags.append("SUB_VP30")
        if tier in {"C", "D", "X"}:
            flags.append("LOW_QUALITY_TIER")
        if prob < 0.20:
            flags.append("VERY_LOW_VP")

        if tier == "A" and prob >= 0.30:
            return "CORE_FOCUS", flags
        if tier == "B" and prob >= 0.30:
            return "SECONDARY_FOCUS", flags
        if tier in {"A", "B"} and prob >= 0.20:
            return "WATCH_SKEPTICAL", flags
        return "LOW_QUALITY_SKEPTICAL", flags

    def _build_verdict_explanation(top: dict, course: str, verdict_row: dict) -> str:
        try:
            from src.intelligence.explanation_generator import generate_decision_explanation as _gen

            race_ctx = {
                "course": course,
                "going": top.get("going") or verdict_row.get("going") or "",
                "distance": top.get("distance") or verdict_row.get("distance") or "",
                "tier": top.get("tier") or verdict_row.get("tier") or verdict_row.get("decision_tier") or "",
            }
            top["tier"] = race_ctx["tier"]
            return _gen(top, race_ctx)
        except Exception:
            return ""

    def _course_master_key(value: str) -> str:
        key = re.sub(r"[^a-z0-9]+", "", str(value or "").lower())
        if key == "wolverhampton":
            return "wolverhamptonaw"
        if key == "utt":
            return "uttoxeter"
        if key == "nby":
            return "newbury"
        return key

    verdicts = []
    for v in raw_verdicts:
        race_id = v.get("race_id", "")
        full_analysis = _prediction_rows_from_analysis(v.get("full_analysis"))
        top = v.get("top", {})
        if not top and full_analysis:
            top = full_analysis[0]
        horse_name = top.get("horse") or v.get("horse") or v.get("horse_name") or ""

        top_prob = _safe_float(v.get("velo_prime_prob", top.get("velo_prime_prob", 0)))
        prob_gap = (
            _safe_float(top.get("prob_gap"))
            if top.get("prob_gap") is not None
            else _derive_prob_gap(top_prob, full_analysis)
        )

        # Governance: prefer live Supabase values (post-migration), fall back to top dict
        gov = gov_by_race.get(race_id, {})
        assigned_product = gov.get("assigned_product") or v.get("assigned_product") or top.get("assigned_product")
        router_reasons = gov.get("router_reasons") or v.get("router_reasons") or top.get("router_reasons") or []
        execution_allowed = gov.get("execution_allowed")
        if execution_allowed is None:
            execution_allowed = v.get("execution_allowed")
        if execution_allowed is None:
            execution_allowed = top.get("execution_allowed")
        assigned_product_source = (
            "supabase_governance"
            if gov.get("assigned_product")
            else "verdict_row"
            if v.get("assigned_product")
            else "verdict_top"
            if top.get("assigned_product")
            else "unresolved"
        )
        meta = meta_map.get(race_id)
        local_meta = local_meta_by_horse.get(_norm_name(horse_name), {})
        course = (
            v.get("course", "")
            or top.get("course", "")
            or (meta.course if meta else "")
            or local_meta.get("course", "")
        )
        off_time = (
            v.get("off_time", "")
            or v.get("race_time", "")
            or top.get("off_time", "")
            or top.get("race_time", "")
            or (meta.off_time if meta else "")
            or local_meta.get("off_time", "")
        )
        race_name = (
            v.get("race_name", "")
            or top.get("race_name", "")
            or (meta.race_name if meta else "")
            or local_meta.get("race_name", "")
        )
        tier = v.get("decision_tier") or v.get("tier", "?")
        cashrun_match = cashrun_by_key.get(
            (
                _norm_course(course),
                _norm_time(off_time),
                _norm_name(horse_name),
            )
        )
        if not cashrun_match:
            cashrun_match = cashrun_by_horse.get(_norm_name(horse_name))

        if router and (not assigned_product or execution_allowed is None or not router_reasons):
            route_data = {
                "decision_tier": tier,
                "confidence_level": top.get("confidence_level", "low"),
                # Same-day persisted verdict rows do not always carry SP yet.
                # Keep the router honest by leaving missing price fields at 0.0
                # rather than fabricating a market price.
                "actual_winner_sp": _safe_float(top.get("sp_dec") or top.get("sp_decimal"), 0.0),
                "prob_gap": prob_gap,
                "track": course,
                "top_horse_draw": top.get("draw"),
                "market_deception_score": _safe_float(
                    v.get("market_deception_score", top.get("market_deception_score", 0))
                ),
                "field_size": len(full_analysis) if isinstance(full_analysis, list) else 0,
                "race_type": top.get("race_type") or top.get("type") or "?",
                "going": top.get("going") or "?",
                "is_handicap": bool(top.get("is_handicap") or False),
                "fav_sp": _derive_fav_sp(full_analysis),
                "velo_prime_prob": top_prob,
                "archetype": top.get("race_archetype") or top.get("archetype") or "?",
            }
            routed = router.route_verdict(route_data)
            if not assigned_product:
                assigned_product = routed.get("assigned_product")
            if not router_reasons:
                router_reasons = routed.get("router_reasons") or []
            if execution_allowed is None:
                execution_allowed = routed.get("execution_allowed", False)
            suffix = "product_router_display_fallback"
            assigned_product_source = (
                suffix if assigned_product_source == "unresolved" else f"{assigned_product_source}+{suffix}"
            )

        if execution_allowed is None:
            execution_allowed = False
        assigned_product = assigned_product or "UNKNOWN"
        operator_read_profile, skepticism_flags = _operator_read_profile(tier, top_prob)

        _eff_conf = (
            top.get("confidence_level_effective")
            or top.get("effective_confidence")
            or ("high" if top_prob >= 0.45 else "normal" if top_prob >= 0.15 else "low")
        )
        _signal_stack = top.get("signal_stack") or v.get("signal_stack")

        # rp_flatline_warning — stored in full_analysis.governance (no migration needed)
        _fa_gov = (
            (v.get("full_analysis") or {}).get("governance", {}) if isinstance(v.get("full_analysis"), dict) else {}
        )
        _flatline_warning = _fa_gov.get("rp_flatline_warning") or top.get("rp_flatline_warning") or None
        _new_build = new_build_by_race.get(str(race_id), {})
        _shadow_row = shadow_by_race.get(str(race_id), {})
        _shadow = _shadow_row.get("shadow") or _shadow_row.get("radical") or _shadow_row
        _shadow_old = _shadow_row.get("old_velo") or {}
        _shadow_passport = _shadow_row.get("passport") or {}
        _tri_row = tri_lane_by_race.get(str(race_id), {})
        _tri_lane = _tri_row.get("tri_lane") or {}
        _tri_review = tri_review_by_race.get(str(race_id), {})
        _deep_agent_row = deep_agent_by_race.get(str(race_id), {})
        _deep_agent = _deep_agent_row.get("agent") or {}
        _deep_evidence = _deep_agent_row.get("evidence") or {}
        _deep_identity = _deep_evidence.get("identity") or {}
        _deep_verdict = _deep_agent.get("agent_verdict")
        _deep_identity_conf = _deep_identity.get("overall_confidence")
        if _deep_verdict == "CASH_RUN_REVIEW" and _deep_identity_conf == "LIVE_CONFIRMED":
            _deep_gate = "GREEN_CASH_REVIEW"
        elif _deep_verdict == "UPGRADE_CANDIDATE_REVIEW" and _deep_identity_conf == "STRONG":
            _deep_gate = "AMBER_UPGRADE_REVIEW"
        elif _deep_identity_conf == "LIVE_CONFLICT" or _deep_verdict in {
            "NO_BET",
            "WATCH_ONLY",
            "PASS_WITH_SUPPORT_REVIEW",
        }:
            _deep_gate = "SUPPRESS_OR_STUDY"
        elif _deep_verdict:
            _deep_gate = "STUDY_ONLY"
        else:
            _deep_gate = None
        _course_key = _course_master_key(course)
        _course_master = course_master_by_key.get(_course_key, {})

        verdicts.append(
            {
                "race_id": race_id,
                "course": course,
                "off_time": off_time,
                "race_name": race_name,
                "horse": horse_name,
                "tier": tier,
                "decision_tier": tier,
                "confidence_level": v.get("confidence_level", top.get("confidence_level", "low")),
                "effective_confidence": _eff_conf,
                "velo_prime_prob": v.get("velo_prime_prob", top.get("velo_prime_prob", 0)),
                "prob_gap": prob_gap,
                "market_deception_score": v.get("market_deception_score", top.get("market_deception_score", 0)),
                "improvement_score": v.get("improvement_score", top.get("improvement_score", 0)),
                "assigned_product": assigned_product,
                "assigned_product_source": assigned_product_source,
                "router_reasons": router_reasons if isinstance(router_reasons, list) else [router_reasons],
                "execution_allowed": execution_allowed,
                "place_prob": v.get("place_prob", top.get("place_prob", 0)),
                "archetype_label": v.get("archetype_label", top.get("archetype_label", "")),
                "cashrun_class": (cashrun_match or {}).get("cashrun_class"),
                "cashrun_score": (cashrun_match or {}).get("final_cashrun_score"),
                "cashrun_confidence": (cashrun_match or {}).get("confidence_level"),
                "cashrun_operator_read": (cashrun_match or {}).get("final_operator_read"),
                "cash_run_flag": bool((cashrun_match or {}).get("cashrun_class") in ("CASHRUN_READY", "CASHRUN_WATCH")),
                "vp30": top_prob >= 0.30,
                "mds_high": float(v.get("market_deception_score", top.get("market_deception_score", 0)) or 0) > 0.50,
                "improve_high": float(v.get("improvement_score", top.get("improvement_score", 0)) or 0) > 0.40,
                "operator_read_profile": operator_read_profile,
                "operator_skepticism_flags": skepticism_flags,
                "signal_stack": _signal_stack,
                "rp_flatline_warning": _flatline_warning,
                "new_build_top3": _new_build.get("lane_a_top3") or [],
                "new_build_runner_count": _new_build.get("runner_count"),
                "declared_runner_count": race_counts_by_id.get(str(race_id)),
                "new_build_passport_coverage": _new_build.get("passport_coverage"),
                "new_build_passport_coverage_pct": _new_build.get("passport_coverage_pct"),
                "new_build_weak_data": _new_build.get("weak_data"),
                "new_build_top_pick_lane": _new_build.get("top_pick_lane"),
                "no_rpr_top_horse": gov.get("no_rpr_top_horse") or "",
                "no_rpr_top_prob": gov.get("no_rpr_top_prob") or 0.0,
                "shadow_action": _shadow.get("action"),
                "shadow_confidence": _shadow.get("confidence"),
                "shadow_win_gate_probability": _shadow.get("win_gate_probability")
                or _shadow_row.get("win_gate_probability"),
                "shadow_frame_gate_probability": _shadow.get("frame_gate_probability")
                or _shadow_row.get("frame_gate_probability"),
                "shadow_passport_available": _shadow.get("passport_available")
                if _shadow.get("passport_available") is not None
                else _shadow_passport.get("passport_available"),
                "shadow_passport_strength_score": _shadow.get("passport_strength_score")
                or _shadow_passport.get("passport_strength_score"),
                "shadow_reasons": _shadow.get("reasons") or [],
                "shadow_warnings": _shadow.get("warnings") or [],
                "shadow_field_band": _shadow.get("field_band"),
                "shadow_odds_band": _shadow.get("odds_band"),
                "shadow_midprice_action": _shadow_old.get("midprice_shadow_action"),
                "tri_lane_action": _tri_lane.get("final_action"),
                "tri_lane_reasons": _tri_lane.get("reasons") or [],
                "tri_lane_ruleset": _tri_lane.get("ruleset"),
                "tri_lane_paper_only": _tri_lane.get("paper_only"),
                "tri_lane_live_execution_allowed": _tri_lane.get("live_execution_allowed"),
                "tri_review_priority": _tri_review.get("priority"),
                "tri_review_instruction": _tri_review.get("agent_instruction"),
                "deep_agent_verdict": _deep_verdict,
                "deep_agent_gate": _deep_gate,
                "deep_agent_identity": _deep_identity_conf,
                "deep_agent_support_score": _deep_agent.get("support_score"),
                "deep_agent_risk_score": _deep_agent.get("risk_score"),
                "deep_agent_recommended_use": _deep_agent.get("recommended_use"),
                "deep_agent_why_wrong": _deep_agent.get("why_velo_may_be_wrong") or [],
                "deep_agent_warnings": _deep_identity.get("warnings") or [],
                "course_master_action": _course_master.get("master_action"),
                "course_master_score": _course_master.get("master_score"),
                "course_master_confidence": _course_master.get("master_confidence"),
                "course_master_reasons": _course_master.get("reasons") or [],
                "course_master_warnings": _course_master.get("warnings") or [],
                "verdict_explanation": _build_verdict_explanation(top, course, v),
            }
        )

    # Old VELO can contain venue-code aliases alongside the real RP-ID race.
    # Never show those as extra races when the exact New Build card identifies
    # the canonical course/time row.
    course_aliases = {
        "NBY": "NEWBURY",
        "UTT": "UTTOXETER",
        "NCS": "NEWCASTLE",
    }

    def _course_time_key(row: dict) -> tuple[str, str]:
        return (
            course_aliases.get(_norm_course(row.get("course", "")), _norm_course(row.get("course", ""))),
            _norm_time(row.get("off_time", "")),
        )

    canonical_numeric_keys = {_course_time_key(row) for row in verdicts if str(row.get("race_id", "")).isdigit()}
    verdicts = [
        row
        for row in verdicts
        if str(row.get("race_id", "")).isdigit() or _course_time_key(row) not in canonical_numeric_keys
    ]

    # Sort by off_time
    verdicts.sort(key=lambda x: x.get("off_time") or "")
    metadata_complete = sum(1 for row in verdicts if row.get("course") and row.get("off_time") and row.get("horse"))
    metadata_coverage = round(metadata_complete / len(verdicts), 4) if verdicts else 0.0

    # ── Commit SHA ───────────────────────────────────────────────────────────
    try:
        railway_sha = os.getenv("RAILWAY_GIT_COMMIT_SHA", "").strip()
        commit = (
            railway_sha[:7]
            if railway_sha
            else (
                _sp.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=root, stderr=_sp.DEVNULL).decode().strip()
            )
        )
    except Exception:
        commit = "unknown"

    date_mismatch = loaded_date != target_date
    governed_card_status = "FALLBACK_USED" if date_mismatch else "PASS_EXACT_DATE"

    return {
        "meta": {
            "status": governed_card_status,
            "requested_date": target_date,
            "loaded_date": loaded_date,
            "source": source_label,
            "message": None if not date_mismatch else "Fallback data used for requested date.",
            "allow_fallback": allow_fallback,
            "date_match": not date_mismatch,
            "stale_data_blocked": False,
            "governed_card_loaded_date": loaded_date,
            "governed_card_status": governed_card_status,
            "sidecar_loaded_date": sidecar_loaded_date,
            "sidecar_status": sidecar_status,
            "sidecar_date_match": sidecar_date_match,
            "cashrun_loaded_date": cashrun_loaded_date,
            "cashrun_status": cashrun_status,
            "cashrun_counts": cashrun_counts,
            "metadata_coverage": metadata_coverage,
            "commit_sha": commit,
            "router_version": "ProductRouter v1 (live-safe)",
            "record_count": len(verdicts),
            "date_mismatch": date_mismatch,
            "gov_overlay": len(gov_by_race) > 0,
            "exact_date_file_present": verdict_path.exists(),
            "new_build_loaded": bool(new_build_by_race),
            "new_build_race_count": len(new_build_by_race),
            "shadow_loaded": bool(shadow_by_race),
            "shadow_race_count": len(shadow_by_race),
            "tri_lane_loaded": bool(tri_lane_by_race),
            "tri_lane_race_count": len(tri_lane_by_race),
            "tri_review_loaded": bool(tri_review_by_race),
            "tri_review_card_count": len(tri_review_by_race),
            "deep_agent_loaded": bool(deep_agent_by_race),
            "deep_agent_card_count": len(deep_agent_by_race),
            "deep_agent_ruleset": "PAPER_ONLY_BACKFILL_GATE_2026_06_21",
            "course_master_loaded": bool(course_master_by_key),
            "course_master_course_count": len(course_master_by_key),
            "course_master_ruleset": "COURSE_MASTER_V1_SIGMA_PLUS_DEEP_AGENT",
        },
        "cashrun": {
            "status": cashrun_status,
            "loaded_date": cashrun_loaded_date,
            "counts": cashrun_counts,
            "rows": cashrun_rows,
        },
        "verdicts": verdicts,
    }


@app.get("/api/dashboard-truth")
async def dashboard_truth(date: str = Query(default=None)):
    """
    Read-only structured truth report for dashboard panels.

    Sources:
      A — Supabase:        pipeline_runs latest + velo_verdicts count today
      B — Local harness:   velo_run_observability_{date}.json
      C — Doctrine:        data/doctrine_scorecard_latest.json
      D — New Build:       data/new_build/sidecar_feed/new_build_signal_{date}.jsonl

    No scoring. No model calls. No writes.
    Every panel carries its source label so the UI can show
    SUPABASE / LOCAL_ARTIFACT / UNAVAILABLE — never ghost-green.
    """
    import json as _json
    import urllib.error
    import urllib.request

    root = pathlib.Path(__file__).parent.parent
    target_date = date or utc_now().strftime("%Y-%m-%d")
    date_tag = target_date.replace("-", "_")
    sb_url = os.getenv("SUPABASE_URL", "")
    # SUPABASE_KEY (anon/publishable) is blocked by RLS on velo_verdicts --
    # confirmed 2026-07-08: identical query returns 0 rows via SUPABASE_KEY,
    # 33 via SUPABASE_SERVICE_ROLE_KEY. Every other read/write path in this
    # pipeline already uses the service-role key; matching that here rather
    # than changing RLS policy itself. This endpoint is read-only.
    sb_key = resolve_supabase_service_key()  # includes SUPABASE_SERVICE_KEY, the name Railway uses

    # ── A. Supabase truth ─────────────────────────────────────────────────────
    sb_truth: dict = {
        "source": "SUPABASE",
        "status": "UNKNOWN",
        "latest_pipeline_run": None,
        "verdict_count_today": None,
        "run_status": None,
        "run_started_at": None,
        "error": None,
    }
    if not sb_url or not sb_key:
        sb_truth["status"] = "SUPABASE_UNAVAILABLE"
        sb_truth["error"] = "SUPABASE_URL or SUPABASE_KEY not configured"
    else:
        _hdrs = {
            "apikey": sb_key,
            "Authorization": f"Bearer {sb_key}",
            "Accept": "application/json",
        }
        try:
            req = urllib.request.Request(
                f"{sb_url}/rest/v1/pipeline_runs"
                # NOTE: pipeline_runs has no completed_at column -- it's
                # finished_at. Confirmed against the live PostgREST OpenAPI
                # schema 2026-07-08 after this endpoint was silently
                # returning SUPABASE_UNAVAILABLE/HTTP 400 for every request.
                f"?select=id,service_name,status,run_state,trigger_source,started_at,finished_at,"
                f"source_date,run_type,races_processed,runners_processed,commit_sha,error_message"
                f"&source_date=eq.{target_date}"
                f"&order=started_at.desc&limit=1",
                headers=_hdrs,
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                rows = _json.loads(resp.read().decode())
            sb_truth["status"] = "CONNECTED"
            if rows:
                r = rows[0]
                sb_truth["latest_pipeline_run"] = r
                sb_truth["run_status"] = r.get("status")
                sb_truth["run_started_at"] = r.get("started_at")
                # velo_verdicts has numeric RP race ids and no race_date column.
                # The durable, date-scoped pipeline terminal row is therefore
                # the honest daily race count; never search race_id for a date.
                sb_truth["verdict_count_today"] = r.get("races_processed")
        except Exception as exc:
            sb_truth["status"] = "SUPABASE_UNAVAILABLE"
            sb_truth["error"] = str(exc)

    # ── B. Local harness truth ────────────────────────────────────────────────
    obs_path, obs = _select_observability_artifact(root, date_tag)

    harness_truth: dict = {"source": "LOCAL_ARTIFACT", "status": "NOT_FOUND", "data": None}
    if obs_path and obs:
        try:
            harness_truth["status"] = "FOUND"
            harness_truth["file"] = obs_path.name
            harness_truth["data"] = {
                "final_status": obs.get("final_status") or obs.get("status") or obs.get("decision_tier_status"),
                "source_label": obs.get("source_label") or obs.get("source_truth"),
                "feature_health": obs.get("feature_health"),
                "warnings": obs.get("warnings", []),
                "generated_at": obs.get("generated_at") or obs.get("timestamp"),
            }
        except Exception as exc:
            harness_truth["status"] = "READ_ERROR"
            harness_truth["error"] = str(exc)

    # ── C. Doctrine scorecard ─────────────────────────────────────────────────
    sc_path = root / "data" / "doctrine_scorecard_latest.json"
    sc_truth: dict = {"source": "LOCAL_ARTIFACT", "status": "NOT_FOUND", "data": None}
    if sc_path.exists():
        try:
            sc = _json.loads(sc_path.read_text(encoding="utf-8"))
            sc_truth["status"] = "FOUND"
            sc_truth["data"] = {
                "gate_progress": sc.get("gate_progress"),
                "tier_a": sc.get("tier_a"),
                "doctrine_vs_market": sc.get("doctrine_vs_market"),
                "generated_at": (sc.get("meta") or {}).get("generated_at"),
            }
        except Exception as exc:
            sc_truth["status"] = "READ_ERROR"
            sc_truth["error"] = str(exc)

    # ── D. New Build sidecar ──────────────────────────────────────────────────
    nb_root = root / "data" / "new_build" / "sidecar_feed"
    sidecar_today = nb_root / f"new_build_signal_{date_tag}.jsonl"
    sidecar_latest = nb_root / "new_build_signal_latest.jsonl"
    sidecar_path = sidecar_today if sidecar_today.exists() else (sidecar_latest if sidecar_latest.exists() else None)

    nb_truth: dict = {"source": "LOCAL_ARTIFACT", "status": "NOT_FOUND", "data": None}
    if sidecar_path:
        try:
            lines = [ln for ln in sidecar_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            records = [_json.loads(ln) for ln in lines]
            dates_in_feed = sorted({r.get("race_date", "")[:10] for r in records if r.get("race_date")})
            nb_truth["status"] = "FOUND"
            nb_truth["file"] = sidecar_path.name
            nb_truth["data"] = {
                "record_count": len(records),
                "dates_in_feed": dates_in_feed,
                "date_matches_today": target_date in dates_in_feed,
                "paper_only": all(r.get("paper_only") for r in records),
                "rpr_violations": sum(1 for r in records if r.get("rpr_violation_flag")),
            }
        except Exception as exc:
            nb_truth["status"] = "READ_ERROR"
            nb_truth["error"] = str(exc)

    # Production dashboard and scoring are separate Railway containers.  The
    # canonical scorecard is their durable bridge and outranks any deploy-time
    # sidecar file.  Use it to prove that New Build actually ran today.
    if sb_url and sb_key:
        try:
            req = urllib.request.Request(
                f"{sb_url}/rest/v1/canonical_model_scorecards"
                f"?select=race_id,horse,rank,model_name,created_at"
                f"&run_date=eq.{target_date}&model_name=eq.NEW_BUILD_LANE_A_MODEL&rank=eq.1",
                headers=_hdrs,
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                canonical_nb = _json.loads(resp.read().decode())
            if canonical_nb:
                nb_truth = {
                    "source": "SUPABASE_CANONICAL",
                    "status": "FOUND",
                    "data": {
                        "record_count": len(canonical_nb),
                        "date_matches_today": True,
                        "paper_only": True,
                        "model_name": "NEW_BUILD_LANE_A_MODEL",
                        "captured_at": max(str(r.get("created_at") or "") for r in canonical_nb),
                    },
                }
        except Exception as exc:
            if nb_truth["status"] == "NOT_FOUND":
                nb_truth["status"] = "READ_ERROR"
                nb_truth["error"] = str(exc)

    # ── E. Old VELO RP newspaper source gate ────────────────────────────────
    gate_path = root / "data" / "reports" / f"old_velo_rp_newspaper_file_gate_{date_tag}.json"
    old_velo_gate_truth: dict = {"source": "LOCAL_ARTIFACT", "status": "NOT_FOUND", "data": None}
    gate, gate_source = _report_artifact("old_velo_rp_gate", target_date, gate_path)
    if gate is not None:
        try:
            old_velo_gate_truth["status"] = gate.get("status", "UNKNOWN")
            old_velo_gate_truth["source"] = (
                "SUPABASE_REPORT_ARTIFACT" if gate_source == "supabase_report_artifacts" else "LOCAL_ARTIFACT"
            )
            old_velo_gate_truth["file"] = gate_path.name
            old_velo_gate_truth["data"] = {
                "blocked_reason": gate.get("blocked_reason"),
                "required_keys": gate.get("required_keys"),
                "excluded_keys": gate.get("excluded_keys"),
                "expected_venues": gate.get("expected_venues"),
                "stage_dir": gate.get("stage_dir"),
                "missing_by_venue": {
                    venue: info.get("missing", [])
                    for venue, info in (gate.get("venues") or {}).items()
                    if info.get("missing")
                },
                "excluded_files_seen": gate.get("excluded_files_seen", []),
            }
        except Exception as exc:
            old_velo_gate_truth["status"] = "READ_ERROR"
            old_velo_gate_truth["error"] = str(exc)

    return {
        "a_supabase": sb_truth,
        "b_local_harness": harness_truth,
        "c_doctrine_scorecard": sc_truth,
        "d_new_build_sidecar": nb_truth,
        "e_old_velo_rp_newspaper_gate": old_velo_gate_truth,
        "meta": {
            "date": target_date,
            "generated_at": utc_now_iso(),
            "no_scoring": True,
            "no_model_calls": True,
            "no_live_writes": True,
            "source_key": {
                "SUPABASE": "Live Supabase REST query — reflects production DB state",
                "LOCAL_ARTIFACT": "Local file on this server — may lag Railway deploys",
                "UNAVAILABLE": "Source unreachable or not configured",
                "NOT_FOUND": "File expected but absent — run the relevant generator script",
            },
        },
    }


# Root endpoint
@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "VÉLØ Oracle API",
        "version": "v1.0",
        "docs": "/docs",
        "health": "/health",
        "dashboard": "/dashboard",
    }


# API v1 endpoints
@app.get("/api/v1/status")
async def api_status(authorized: bool = Depends(verify_api_key)):
    """API status endpoint"""
    return {"status": "operational", "version": "v1.0", "timestamp": utc_now_iso()}


@app.get("/api/v1/build-fingerprint")
async def build_fingerprint():
    """Deploy probe — resolves commit SHA from Railway runtime env vars.

    Returns the full ``RAILWAY_GIT_COMMIT_SHA`` injected by Railway at deploy
    time.  If the env var is absent (local dev, Docker without build args) the
    response carries an explicit ``"unknown"`` state so callers can distinguish
    a missing value from a stale hardcoded one.
    """
    import os as _os

    raw_sha = _os.getenv("RAILWAY_GIT_COMMIT_SHA", "").strip()
    commit_short = raw_sha[:7] if len(raw_sha) >= 7 else None

    if commit_short:
        commit_status = "resolved"
        commit_value = commit_short
        commit_full = raw_sha
    else:
        commit_status = "unknown"
        commit_value = "unknown"
        commit_full = "unknown"

    return {
        "commit": commit_value,
        "commit_full": commit_full,
        "commit_status": commit_status,
        "railway_service": _os.getenv("RAILWAY_SERVICE_NAME", "unknown"),
        "railway_environment": _os.getenv("RAILWAY_ENVIRONMENT_NAME", "unknown"),
        "has_write_reject_event": True,
        "timestamp": utc_now_iso(),
    }


# Prediction endpoints
@app.post("/api/v1/predict/quick")
async def predict_quick(race_data: dict, authorized: bool = Depends(verify_api_key)):
    """
    Quick single-runner prediction (SQPE v17 + VELO_PRIME_prob where available).

    Accepts: {"runner": {...}, "race": {...}}
    Returns: probability, velo_prime_prob, overlay, model_version
    """
    try:
        from app.services.model_manager import get_model_manager
        from workers.racing_api_normalizer import normalize_race, normalize_runner

        mm = get_model_manager()
        runner = race_data.get("runner", {})
        race = race_data.get("race", {})

        # Normalize inputs through canonical schema
        norm_runner = normalize_runner(runner)
        norm_race = normalize_race({**race, "runners": [runner]})

        sqpe_prob = mm.predict_sqpe(runner=norm_runner, race=norm_race)

        odds = norm_runner.get("best_odds_decimal") or 0
        overlay = mm.detect_overlay(sqpe_prob, float(odds)) if odds else {"is_overlay": False, "edge": 0.0}

        return {
            "probability": round(sqpe_prob, 4),
            "velo_prime_prob": round(
                sqpe_prob, 4
            ),  # same as SQPE for single-runner; use /predict/race for full ensemble
            "overlay": overlay,
            "model_version": mm.model_versions.get("sqpe", "unknown"),
            "ensemble_version": "sqpe_only_single_runner",
        }

    except Exception as e:
        logger.error(f"Prediction failed: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/v1/predict/race")
async def predict_race(race_data: dict, persist: bool = False, authorized: bool = Depends(verify_api_key)):
    """
    Full race prediction using VELO_PRIME_prob meta-ensemble.

    Accepts a normalized race dict (output of racing_api_normalizer.normalize_race())
    OR a raw Racing API Standard racecard entry.

    Query param:  ?persist=true  to write top verdict to velo_verdicts in Supabase.

    Returns:
        Ranked list of runners with velo_prime_prob + all specialist scores
        + macro regime context.
    """
    try:
        from app.services.velo_prime_service import persist_race_predictions, score_race_velo_prime
        from workers.racing_api_normalizer import normalize_race

        # Accept either pre-normalized or raw racecard
        if "runners" not in race_data:
            raise HTTPException(status_code=400, detail="race_data must contain 'runners' list")

        norm_race = normalize_race(race_data)
        predictions = score_race_velo_prime(norm_race, sentient_state=_sentient_state)

        if persist:
            # Resolve tier for top pick for persistence truth
            tier = "D"
            if predictions:
                from scripts.ops.run_prime_today import synthesize_decision

                top = predictions[0]
                second = predictions[1] if len(predictions) > 1 else {}
                sec_prob = float(second.get("velo_prime_prob") or 0)
                tier, _ = synthesize_decision(top, sec_prob, field_size=len(predictions))

            from scripts.ops.runtime_truth_support import get_commit_sha

            commit_sha = get_commit_sha()
            persist_race_predictions(norm_race, predictions, decision_tier=tier, commit_sha=commit_sha)

        return {
            "race_id": norm_race.get("race_id"),
            "course": norm_race.get("course"),
            "off_time": norm_race.get("off_time"),
            "field_size": len(norm_race.get("runners", [])),
            "ensemble_version": "velo_prime_v1",
            "predictions": predictions,
            "top_pick": predictions[0] if predictions else None,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Race prediction failed: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/v1/predict/full")
async def predict_full(race_data: dict, authorized: bool = Depends(verify_api_key)):
    """
    Full prediction with intelligence layers — NOT YET IMPLEMENTED.
    Use /api/v1/predict/race for the live scoring path.
    """
    raise HTTPException(status_code=501, detail="Not implemented — use /api/v1/predict/race for live scoring")


# System endpoints
@app.get("/api/v1/system/models")
async def get_models(authorized: bool = Depends(verify_api_key)):
    """Get loaded models and versions"""
    try:
        from app.ml.model_ops.loader import get_loaded_models

        models = get_loaded_models()

        return {"models": models, "count": len(models), "timestamp": utc_now_iso()}

    except Exception as e:
        logger.error(f"Get models failed: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


# ── Telegram Bot Webhook ──────────────────────────────────────────────────────
# velo_agent_bot — conversational intelligence via VoxAgent
# Token: TELEGRAM_BOT_TOKEN  |  Webhook set at startup

_TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
_TG_BOT_URL = os.getenv("RAILWAY_SERVICE_VELO_ORACLE_URL", "")

# Webhook Memory Guard Configuration
_MAX_VOX_AGENTS = int(os.getenv("MAX_VOX_AGENTS", "50"))
_WHITELISTED_USERS = {int(u.strip()) for u in os.getenv("WHITELISTED_TELEGRAM_USERS", "").split(",") if u.strip()}

# Bounded agent store (LRU cache using OrderedDict)
_vox_agents: OrderedDict[int, object] = OrderedDict()


def _get_vox_agent(user_id: int):
    """Get or create VoxAgent with LRU eviction policy."""
    # 1. Identity Gate (Optional but recommended)
    if _WHITELISTED_USERS and user_id not in _WHITELISTED_USERS:
        logger.warning(f"[bot] Unauthorized user {user_id} blocked by whitelist")
        return None

    # 2. LRU Retrieval/Eviction
    if user_id in _vox_agents:
        # Move to end (most recently used)
        _vox_agents.move_to_end(user_id)
        return _vox_agents[user_id]

    # 3. Size Guard
    if len(_vox_agents) >= _MAX_VOX_AGENTS:
        # Evict oldest (first item)
        oldest_id, _ = _vox_agents.popitem(last=False)
        logger.info(f"[bot] Memory Guard: evicted oldest agent instance {oldest_id}")

    try:
        from workers.velo_vox.agent_loop import VoxAgent

        agent = VoxAgent(user_id=user_id)
        _vox_agents[user_id] = agent
        return agent
    except Exception as e:
        logger.error(f"[bot] VoxAgent init failed for user {user_id}: {e}")
        return None


def _tg_send(chat_id: int, text: str) -> bool:
    """Send a message via the bot token (sync, stdlib only)."""
    if not _TG_TOKEN:
        return False
    try:
        body = json.dumps({"chat_id": chat_id, "text": text[:4096]}).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{_TG_TOKEN}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except urllib.error.HTTPError as e:
        logger.warning(f"[bot] Telegram send HTTP {e.code}: {e.reason}")
        return False
    except Exception as e:
        logger.warning(f"[bot] Telegram send failed: {e}")
        return False


def _register_webhook() -> None:
    """Tell Telegram to POST updates to our /telegram/webhook endpoint."""
    if not _TG_TOKEN or not _TG_BOT_URL:
        logger.warning(
            "[bot] Skipping webhook registration — TELEGRAM_BOT_TOKEN or RAILWAY_SERVICE_VELO_ORACLE_URL not set"
        )
        return
    webhook_url = f"https://{_TG_BOT_URL}/telegram/webhook"
    try:
        body = json.dumps({"url": webhook_url, "drop_pending_updates": True}).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{_TG_TOKEN}/setWebhook",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read())
            if result.get("ok"):
                logger.info(f"[bot] Webhook registered → {webhook_url}")
            else:
                logger.warning(f"[bot] Webhook registration failed: {result}")
    except Exception as e:
        logger.warning(f"[bot] Webhook registration error: {e}")


@app.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    """Receive Telegram updates. No auth — Telegram posts here directly."""
    try:
        update = await request.json()
    except Exception:
        return JSONResponse(status_code=200, content={"ok": True})

    # Extract message — handle regular messages only
    message = update.get("message") or update.get("edited_message")
    if not message:
        return JSONResponse(status_code=200, content={"ok": True})

    chat_id = message.get("chat", {}).get("id")
    user_id = message.get("from", {}).get("id")
    text = message.get("text", "").strip()

    if not chat_id or not text:
        return JSONResponse(status_code=200, content={"ok": True})

    # /start command
    if text == "/start":
        agent = _get_vox_agent(user_id)
        if agent:
            try:
                agent.reset()
            except Exception:
                pass
        _tg_send(
            chat_id,
            "VELO Agent online.\n\n"
            "Ask me about today's races, a horse, trainer, or tomorrow's card.\n"
            "Talk naturally — no commands needed.",
        )
        return JSONResponse(status_code=200, content={"ok": True})

    # /reset command
    if text == "/reset":
        if user_id in _vox_agents:
            del _vox_agents[user_id]
        _tg_send(chat_id, "Conversation cleared.")
        return JSONResponse(status_code=200, content={"ok": True})

    # All other text → VoxAgent
    agent = _get_vox_agent(user_id)
    if not agent:
        _tg_send(chat_id, "Agent unavailable — check server logs.")
        return JSONResponse(status_code=200, content={"ok": True})

    # Run VoxAgent in thread executor (it's synchronous)
    loop = asyncio.get_event_loop()
    try:
        response = await loop.run_in_executor(None, lambda: agent.chat(text))
    except Exception as e:
        logger.error(f"[bot] VoxAgent error user={user_id}: {e}")
        _tg_send(chat_id, f"Error: {e}")
        return JSONResponse(status_code=200, content={"ok": True})

    # Split long responses at Telegram's 4096 char limit
    for i in range(0, len(response), 4096):
        _tg_send(chat_id, response[i : i + 4096])

    return JSONResponse(status_code=200, content={"ok": True})


# Error handlers
@app.exception_handler(404)
async def not_found_handler(request, exc):
    """Handle 404 errors"""
    return JSONResponse(
        status_code=404,
        content={"error": "Not found", "path": str(request.url), "timestamp": utc_now_iso()},
    )


@app.exception_handler(500)
async def server_error_handler(request, exc):
    """Handle 500 errors — include detail in non-production environments."""
    logger.error(f"Server error: {exc}", exc_info=True)
    detail = str(exc) if os.getenv("API_ENV", "production") != "production" else "Internal server error"
    return JSONResponse(status_code=500, content={"error": detail, "timestamp": utc_now_iso()})


# Startup/shutdown are handled by the lifespan context manager above.


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", 8000)), reload=ENV != "production")


@app.get("/api/rich-context-50")
async def rich_context_50(date: str = Query(default=None)):
    """Read-only per-runner FormFav feature matrix, never a fabricated prediction."""
    import datetime as _dt
    d = date or _dt.date.today().isoformat()
    if not _DATE_RE.fullmatch(d):
        return JSONResponse({"error": "invalid date"}, status_code=400)
    path = pathlib.Path(__file__).parent.parent / "data" / "reports" / f"formfav_uk_shadow_features_{d.replace('-', '_')}.json"
    packet, source = _report_artifact("formfav_uk_shadow_features", d, path)
    if not packet:
        return {"date": d, "available": False, "races": [], "feature_count": 0, "shadow_only": True}
    races = []
    feature_names = set()
    for race in packet.get("races") or []:
        horses = []
        for runner in race.get("runners") or []:
            features = {k: v for k, v in runner.items() if k.startswith("ff_") and not k.endswith("_raw_attached")}
            feature_names.update(features)
            present = sum(v is not None for v in features.values())
            horses.append({"horse": runner.get("horse_name"), "features": features,
                           "present": present, "missing": len(features)-present,
                           "quality": runner.get("ff_quality_tier")})
        races.append({"race_id": race.get("race_id"), "course": race.get("course"),
                      "off_time": race.get("off_time"), "runners": horses})
    return {"date": d, "available": True, "source": source, "feature_count": len(feature_names),
            "feature_names": sorted(feature_names), "races": races,
            "shadow_only": True, "production_influence": False,
            "trained_50_feature_model": False,
            "note": "Feature inspection, not a trained 50+ feature prediction. Existing challenger predictions are separate."}
