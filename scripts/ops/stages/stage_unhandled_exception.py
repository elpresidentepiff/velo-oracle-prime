"""
S33 — Unhandled-exception harness for the race-day entrypoint.

Best-effort observability on the UNCONTROLLED exit path: write an observability
packet, close the active pipeline_runs row as FAIL, then return so the caller
re-raises. The exception may have occurred before date_str or commit_sha were
resolved, so nothing here is guaranteed.
Classification: OBSERVABILITY_MANDATORY_ON_CONTROLLED_EXIT_PATHS
(Controlled paths: PASS / FAIL / DEGRADED / BLOCKED; uncontrolled path: best-effort only.)
"""
from __future__ import annotations


def report_unhandled_exception(exc: BaseException) -> None:
    import os
    from datetime import date as _exc_date

    try:
        from write_velo_run_observability import (
            build_observability_packet as _build_obs_packet,
            write_observability_packet as _write_obs_packet,
        )

        _exc_date_str = _exc_date.today().isoformat()
        _exc_sha = (os.getenv("RAILWAY_GIT_COMMIT_SHA") or os.getenv("GIT_COMMIT_SHA") or "unknown")[:40]
        _obs_exc = _build_obs_packet(
            date_str=_exc_date_str,
            source_truth="SOURCE_UNKNOWN_BLOCK",
            feature_health="BLOCKED",
            active_formula="UNHANDLED_EXCEPTION",
            excluded_live_components=[],
            race_scoring_coverage_pct=0.0,
            persistence_status="FAIL",
            supabase_write_attempt_success=False,
            decision_tier_status="EXCEPTION",
            learning_gate="BLOCKED_EXCEPTION",
            next_safe_command="python scripts/ops/velo_session_start_check.py",
            warnings=[f"UNHANDLED_EXCEPTION: {type(exc).__name__}: {str(exc)[:200]}"],
            gate_fires={"gate_source_unknown_block": False},
            extra={"git_commit_sha": _exc_sha, "exception_type": type(exc).__name__},
        )
        _write_obs_packet(_obs_exc)
    except Exception as _obs_exc_err:
        # Observability write itself failed — print only, do not mask original
        print(f"  [HARNESS WARN] Exception-path observability write failed: {_obs_exc_err}")

    # ─────────────────────────────────────────────────────────────────────
    from app.core.runtime_env import resolve_supabase_service_key, resolve_supabase_url

    _sb_url = resolve_supabase_url()
    _sb_key = resolve_supabase_service_key()
    active_run_id = (os.getenv("_ACTIVE_PIPELINE_RUN_ID") or "").strip()
    if active_run_id and _sb_url and _sb_key:
        try:
            from supabase import create_client as _sb_create

            from scripts.ops.stages.stage_pipeline_run import _close_pipeline_run

            _db = _sb_create(_sb_url, _sb_key)
            _close_pipeline_run(_db, active_run_id, "FAIL", 0, 0, str(exc))
        except Exception:
            pass
