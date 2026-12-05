import logging
import os

log = logging.getLogger(__name__)


def run_db_init(
    date_str: str,
    persistence_enabled: bool,
    notify_enabled: bool,
    rescore_reason,
    _gate,
    _timer,
) -> dict:
    from supabase import create_client as _sb_create
    from scripts.ops.stages.helpers import resolve_supabase_url, resolve_supabase_service_key
    from scripts.ops.stages.stage_pipeline_run import _open_pipeline_run

    _sb_url = resolve_supabase_url()
    _sb_key = resolve_supabase_service_key()
    db = _sb_create(_sb_url, _sb_key) if _sb_url and _sb_key else None

    run_open = (
        _open_pipeline_run(db, date_str, rescore_reason=rescore_reason)
        if (db and persistence_enabled)
        else None
    )
    run_id = run_open.run_id if run_open else None
    os.environ["_ACTIVE_PIPELINE_RUN_ID"] = run_id or ""

    if not persistence_enabled:
        print("  pipeline_run: SKIPPED — dry-run mode (no persistence side effects)")
    elif not db:
        print("  pipeline_run: SKIPPED — no Supabase creds (monitoring blind this run) ⚠")
    elif run_open and run_open.blocked_reason:
        log.error("pipeline_run blocked: %s", run_open.blocked_reason)
        print(f"  pipeline_run: BLOCKED — {run_open.blocked_reason}")
        return {
            "status": "BLOCKED",
            "exit_code": 1,
            "date_str": date_str,
            "notifications_enabled": notify_enabled,
            "persistence_enabled": persistence_enabled,
            "db": db,
            "run_id": run_id,
            "run_open": run_open,
        }
    elif run_open and run_open.error:
        log.error("pipeline_run open failed: %s", run_open.error)
        print(f"  pipeline_run: OPEN FAILED — {run_open.error} ⚠")
        return {
            "status": "BLOCKED",
            "exit_code": 1,
            "date_str": date_str,
            "notifications_enabled": notify_enabled,
            "persistence_enabled": persistence_enabled,
            "db": db,
            "run_id": run_id,
            "run_open": run_open,
        }
    else:
        print(f"  pipeline_run: {run_id}")

    return {"db": db, "run_id": run_id, "run_open": run_open}