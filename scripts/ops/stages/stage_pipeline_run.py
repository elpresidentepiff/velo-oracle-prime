"""Extracted from run_prime_today.py by VELORIUM."""

from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from app.core.runtime_env import get_commit_sha, resolve_runtime_environment, utc_now
from scripts.ops.stages.stage_db import sb_get

logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent.parent.parent
_PIPELINE_SERVICE_NAME = "velo-prime-scoring"


@dataclass
class PipelineRunOpenResult:
    run_id: str | None = None
    error: str | None = None
    blocked_reason: str | None = None


def _validate_supplied_run_id(db, run_id: str, service_name: str, date_str: str) -> PipelineRunOpenResult:
    """Validate a caller-supplied PIPELINE_RUN_ID before trusting it as an already-claimed
    lock (SCORING-RUN-ADMISSION-HARDENING-01, P0-3).

    A supplied run_id previously bypassed the insert-and-collide admission path entirely
    with no verification -- a wrong or stale value would silently let scoring proceed
    believing a parent trigger already owns the lock, when it may not. Every dimension
    below must match or this hard-aborts rather than silently creating/reusing a run.
    """
    try:
        resp = (
            db.table("pipeline_runs")
            .select("id, service_name, source_date, run_state, status")
            .eq("id", run_id)
            .execute()
        )
    except Exception as e:
        return PipelineRunOpenResult(error=f"could not validate supplied PIPELINE_RUN_ID {run_id}: {e}")

    rows = resp.data or []
    if not rows:
        return PipelineRunOpenResult(error=f"supplied PIPELINE_RUN_ID {run_id} does not exist in pipeline_runs")

    row = rows[0]
    if row.get("service_name") != service_name:
        return PipelineRunOpenResult(
            error=(
                f"supplied PIPELINE_RUN_ID {run_id} belongs to service_name="
                f"{row.get('service_name')!r}, expected {service_name!r}"
            )
        )
    if row.get("source_date") != date_str:
        return PipelineRunOpenResult(
            error=(
                f"supplied PIPELINE_RUN_ID {run_id} belongs to source_date="
                f"{row.get('source_date')!r}, expected {date_str!r}"
            )
        )
    if row.get("run_state") != "running":
        return PipelineRunOpenResult(
            error=(
                f"supplied PIPELINE_RUN_ID {run_id} has run_state={row.get('run_state')!r}, "
                "expected 'running' -- refusing to treat a non-running row as an active lock"
            )
        )
    if row.get("status") is not None:
        return PipelineRunOpenResult(
            error=(
                f"supplied PIPELINE_RUN_ID {run_id} has non-null status={row.get('status')!r} "
                "while run_state='running' -- inconsistent row, refusing to trust it"
            )
        )
    return PipelineRunOpenResult(run_id=run_id)


def _write_rescore_authorization_artifact(
    *, date_str: str, reason: str, prior_run_ids: list[str], new_run_id: str, trigger_source: str
) -> Path:
    """Append-only audit record for an authorised rescore (P0-2). Never overwrites or
    deletes anything -- one new file per authorisation, filename includes a timestamp so
    repeated authorisations for the same date each get their own permanent record."""
    out_dir = ROOT / "data" / "reports" / "rescore_authorizations"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = utc_now().strftime("%Y%m%dT%H%M%SZ")
    out_path = out_dir / f"{date_str.replace('-', '_')}_{ts}.json"
    out_path.write_text(
        json.dumps(
            {
                "source_date": date_str,
                "reason": reason,
                "prior_completed_pass_run_ids": prior_run_ids,
                "new_run_id": new_run_id,
                "trigger_source": trigger_source,
                "authorized_at": utc_now().isoformat().replace("+00:00", "Z"),
                "service_name": _PIPELINE_SERVICE_NAME,
            },
            indent=2,
        )
    )
    return out_path


def _open_pipeline_run(db, date_str: str, rescore_reason: str | None = None) -> PipelineRunOpenResult:
    """Open a pipeline_runs row.

    Three admission checks, in order (SCORING-RUN-ADMISSION-HARDENING-01):

    1. A caller-supplied PIPELINE_RUN_ID is validated, not trusted blindly (P0-3) --
       must exist, match this service_name and source_date, and be run_state='running'
       with a null status.
    2. Completed-PASS admission gate (P0-1): if this date already has one or more
       completed/PASS rows for this service, a fresh run is blocked by default --
       production history shows this was routine, not exceptional (four separate
       completed/PASS runs recorded for 2026-07-14 alone). Only an explicit
       --authorised-rescore-reason bypasses this, and every use is logged to an
       append-only artifact (P0-2) -- it never deletes or overwrites the prior row(s).
    3. Age-gate cleanup + insert-and-collide against the real database uniqueness
       constraint (idx_pipeline_runs_active_service_date, a partial unique index on
       (service_name, source_date) WHERE run_state='running') for true concurrent
       overlap -- this part pre-dates this change and was confirmed atomic by a live
       concurrent-insert test against a real Postgres instance, not only a mock.
    """
    SERVICE = _PIPELINE_SERVICE_NAME
    AGE_GATE_HOURS = 24
    now = utc_now()
    existing_run_id = os.getenv("PIPELINE_RUN_ID", "").strip()

    if existing_run_id:
        return _validate_supplied_run_id(db, existing_run_id, SERVICE, date_str)

    # P0-1: completed-PASS admission gate -- checked before any running-row insert attempt.
    try:
        completed = (
            db.table("pipeline_runs")
            .select("id, started_at, finished_at, commit_sha")
            .eq("service_name", SERVICE)
            .eq("source_date", date_str)
            .eq("run_state", "completed")
            .eq("status", "PASS")
            .execute()
        )
    except Exception as e:
        return PipelineRunOpenResult(error=f"completed-PASS admission check failed: {e}")

    prior_rows = completed.data or []
    if prior_rows:
        prior_ids = [r["id"] for r in prior_rows]
        detail = "; ".join(
            f"id={r['id']} started={r.get('started_at')} finished={r.get('finished_at')} sha={r.get('commit_sha')}"
            for r in prior_rows
        )
        if not rescore_reason:
            return PipelineRunOpenResult(
                blocked_reason=(
                    f"{date_str} already has {len(prior_rows)} completed PASS scoring run(s) "
                    f"for {SERVICE} -- not re-scoring. Use --authorised-rescore-reason to override "
                    f"with an audited exception. Prior runs: {detail}"
                )
            )
        print(f"  [pipeline_runs] AUTHORISED RESCORE ({rescore_reason!r}) overriding {len(prior_rows)} prior PASS run(s): {detail}")

    try:
        # Find existing running rows scoped to this service + date
        try:
            existing = (
                db.table("pipeline_runs")
                .select("id, started_at")
                .eq("service_name", SERVICE)
                .eq("source_date", date_str)
                .eq("run_state", "running")
                .execute()
            )

            for row in existing.data or []:
                try:
                    started = datetime.fromisoformat(row["started_at"].rstrip("Z"))
                    if started.tzinfo is None:
                        started = started.replace(tzinfo=now.tzinfo)
                except Exception:
                    started = now - timedelta(hours=AGE_GATE_HOURS + 1)  # treat as stale

                age_hours = (now - started).total_seconds() / 3600
                if age_hours >= AGE_GATE_HOURS:
                    # Stale — close as FAIL and allow new run
                    db.table("pipeline_runs").update(
                        {
                            "run_state": "completed",
                            "status": "FAIL",
                            "finished_at": now.isoformat().replace("+00:00", "Z"),
                            "error_message": f"Closed by age gate ({age_hours:.1f}h stale): superseded by new run",
                        }
                    ).eq("id", row["id"]).execute()
                    print(f"  [pipeline_runs] age-gate closed stale run {row['id']} ({age_hours:.1f}h)")
                else:
                    # Recent running row — warn; the insert below still relies on the real
                    # DB uniqueness constraint to actually block a true concurrent overlap.
                    print(
                        f"  [pipeline_runs] WARNING: run already running (id={row['id']}, age={age_hours:.1f}h). Proceeding anyway."
                    )
        except Exception as e:
            print(f"  [pipeline_runs] stale-run cleanup failed (non-fatal): {e}")

        trigger_src = os.getenv("TRIGGER_SOURCE", "manual") or "manual"
        env_str = resolve_runtime_environment()
        row = {
            "id": str(uuid.uuid4()),
            "service_name": SERVICE,
            "run_type": "authorised_rescore" if rescore_reason else "daily_scoring",
            "source_date": date_str,
            "run_state": "running",
            "status": None,  # explicit NULL overrides DB DEFAULT 'in_progress'
            "trigger_source": trigger_src,
            "started_at": now.isoformat().replace("+00:00", "Z"),
            "environment": env_str,
            "commit_sha": get_commit_sha(),
        }
        resp = db.table("pipeline_runs").insert(row).execute()
        if resp.data:
            new_run_id = resp.data[0]["id"]
            if rescore_reason and prior_rows:
                artifact_path = _write_rescore_authorization_artifact(
                    date_str=date_str,
                    reason=rescore_reason,
                    prior_run_ids=prior_ids,
                    new_run_id=new_run_id,
                    trigger_source=trigger_src,
                )
                print(f"  [pipeline_runs] rescore authorization artifact: {artifact_path}")
            return PipelineRunOpenResult(run_id=new_run_id)
        return PipelineRunOpenResult(error="pipeline_runs insert returned no data")
    except Exception as e:
        detail = str(e)
        print(f"  [pipeline_runs] open failed: {detail}")
        if "duplicate key" in detail.lower() or "unique" in detail.lower():
            return PipelineRunOpenResult(blocked_reason="run already running (db uniqueness guard)")
        return PipelineRunOpenResult(error=detail)


def _close_pipeline_run(db, run_id: str | None, status: str, races: int, runners: int, error: str | None = None):
    """Close a pipeline_runs row with final stats."""
    if status == "PASS" and (races <= 0 or runners <= 0):
        status = "FAIL"
        error = "EMPTY_SCORING_RUN"
    if not run_id:
        return
    try:
        patch = {
            "run_state": "completed",
            "status": status,
            "finished_at": utc_now().isoformat().replace("+00:00", "Z"),
            "races_processed": races,
            "runners_processed": runners,
            "commit_sha": get_commit_sha(),
        }
        if error:
            patch["error_message"] = error[:500]
        db.table("pipeline_runs").update(patch).eq("id", run_id).execute()
    except Exception as e:
        print(f"  [pipeline_runs] close failed: {e}")
