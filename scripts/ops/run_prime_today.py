"""
VELO PRIME Race-Day Execution
==============================
Canonical race-day chain using REAL PRIME scoring path.
Self-contained: uses Racing Post 'One Truth' data from local cache or RP merged.

Chain:
  RACECARDS (cache or RP) -> NORMALIZE -> score_race_velo_prime -> persist_race_predictions -> TELEGRAM

Rules:
  - Raw payloads NEVER reach workers — normalize first, always
  - Supabase is system of record
  - Run is not complete unless all 3: generated + Telegram + Supabase
  - Cache is used when present; RP merged is the fallback
  - No shared filesystem required — safe for Railway cron

Usage:
    python scripts/run_prime_today.py [--date YYYY-MM-DD]

Railway cron command:
    python scripts/run_prime_today.py
"""

import argparse
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

from app.core.runtime_env import (  # noqa: E402
    load_optional_env_file,
    resolve_runtime_environment,
    resolve_supabase_service_key,
    resolve_supabase_url,
    utc_now,
)
from runtime_truth_support import append_telegram_event, get_commit_sha  # noqa: E402
from scripts.ops.stages.helpers import (
    effective_confidence,
    _apply_archetype,
    _apply_tie_v3_gate,
    synthesize_decision,
    _add_secondary_signals,
    _load_bha_or_diff_lookup,
    _attach_bha_or_diff,
    _load_bha_perf_lookup,
    _surf_traj_slope,
    _attach_bha_perf_trajectory,
    _apply_bha_or_diff_to_rpdc,
    _attach_rpdc_from_row,
    _attach_rpdc,
    _rpdc_defaults,
    build_decision_card,
    _signal_stack_float,
    _norm_horse_name,
    _resolve_signal_stack_runner,
    _resolve_signal_stack_odds,
    _signal_stack_badges_and_risks,
    _render_signal_badge_line,
    _build_place_signal_tg,
    render_signal_attribution_panel,
    build_governed_card,
    card_overall_label,
    _derive_rpd_evidence,
    TIER_LABELS,
    TIER_ACTIONS,
    SIGNAL_STACK_EVIDENCE,
    SIGNAL_STACK_OPERATOR_NOTE,
    VP_DRAG_NOTE,
    MID_PRICE_NOTE,
    SHORT_FAV_NOTE,
)

log = logging.getLogger("velo.run_prime")

_BHA_OR_DIFF_LOOKUP: dict[str, dict[str, int]] = {}  # {norm_name: {disc: diff}} loaded once
_BHA_PERF_LOOKUP: dict[str, list] = {}  # {norm_name: [(surf, fig|None), ...]} loaded once


from scripts.ops.stages.stage_timer import _RuntimeTimer  # noqa: E402

import dataclasses as _dc
from scripts.ops.stages.stage_db import (
    configure_db_access,
    sb_get,
    _fetch_race_rpdc,
    _get_day_rpdc_name_map,
    _resolve_persistence_modes,
)
from scripts.ops.stages.stage_pipeline_run import (
    PipelineRunOpenResult,
    _validate_supplied_run_id,
    _write_rescore_authorization_artifact,
    _open_pipeline_run,
    _close_pipeline_run,
)

from scripts.ops.stages.stage_gate import StageGate, _gate, _require_gate  # noqa: E402


TODAY = datetime.now().strftime("%Y_%m_%d")
TODAY_DISPLAY = datetime.now().strftime("%d %b %Y")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
_TG_DATE = ""
_TG_SERVICE = "velo-prime-scoring"
_TG_NOTIFY_ENABLED = True

CANONICAL_ENDPOINT = "https://velo-oracle-production.up.railway.app"


# _legacy_tg → stages/stage_telegram.py


# tg → stages/stage_telegram.py


from scripts.ops.stages.stage_options import RunPrimeOptions, RunPrimeResult  # noqa: E402
# PipelineRunOpenResult → stages/stage_pipeline_run.py


def _bootstrap_runtime(env_file: str | None = None, notify: bool = True) -> None:
    global TOKEN, CHAT_ID, _SB_URL, _SB_KEY, _SB_HDRS, _BHA_OR_DIFF_LOOKUP, _BHA_PERF_LOOKUP

    load_optional_env_file(env_file or ROOT / ".env")
    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN") if notify else ""
    CHAT_ID = os.getenv("TELEGRAM_CHAT_ID") if notify else ""
    _SB_URL = resolve_supabase_url()
    _SB_KEY = resolve_supabase_service_key()
    if not _SB_URL or not _SB_KEY:
        print("  ⚠ Supabase credentials missing. Persistent truth will be SKIPPED.")
        print("  ⚠ Fallback: Use the Supabase Dashboard directly to verify historical records or run with --dry-run.")
    _SB_HDRS = {
        "apikey": _SB_KEY,
        "Authorization": f"Bearer {_SB_KEY}",
        "Accept": "application/json",
    }
    _BHA_OR_DIFF_LOOKUP = _load_bha_or_diff_lookup()
    _BHA_PERF_LOOKUP = _load_bha_perf_lookup()
    configure_db_access(_SB_URL, _SB_KEY, _SB_HDRS)


# ── HARNESS: source truth enforcement + observability writer (Phase 2) ─────────
from src.velo.source_truth_enforcer import (
    SourceTruthBlockError as _SourceTruthBlockError,
    SourceTruthDegradedWarning as _SourceTruthDegradedWarning,
    enforce_source_truth as _enforce_source_truth,
)
from write_velo_run_observability import (
    build_observability_packet as _build_obs_packet,
    write_observability_packet as _write_obs_packet,
)
from scripts.ops.stages.stage_racecard import load_racecards, _emit_daily_truth_packet  # noqa: E402
from scripts.ops.stages.stage_telegram import (
    _legacy_tg,
    tg,
)
from scripts.ops.stages.stage_step5_telegram import run_step5_telegram  # noqa: E402
from scripts.ops.stages.stage_step6_backup import run_step6_backup_and_timing  # noqa: E402
from scripts.ops.stages.stage_step7_exit import run_step7_counts_and_exit  # noqa: E402
from scripts.ops.stages.stage_scoring_readiness_gate import run_scoring_readiness_gate  # noqa: E402
from scripts.ops.stages.stage_preflight_gate import run_preflight_gate  # noqa: E402
from scripts.ops.stages.stage_flatline_summary import run_flatline_summary  # noqa: E402
from scripts.ops.stages.stage_governed_card_summary import run_governed_card_summary  # noqa: E402
from scripts.ops.stages.stage_step4_persist import run_step4_persist  # noqa: E402
from scripts.ops.stages.stage_feature_degradation_gate import run_feature_degradation_gate  # noqa: E402
from scripts.ops.stages.stage_official_handicap_ledger import run_official_handicap_ledger  # noqa: E402
from scripts.ops.stages.stage_rich_context_overlay import run_rich_context_overlay  # noqa: E402
from scripts.ops.stages.stage_normalize_races import run_normalize_races  # noqa: E402
from scripts.ops.stages.stage_prime_scoring_loop import run_prime_scoring_loop  # noqa: E402
from scripts.ops.stages.stage_db_init import run_db_init  # noqa: E402
from scripts.ops.stages.stage_racecard_completeness_gate import run_racecard_completeness_gate  # noqa: E402
from scripts.ops.stages.stage_source_truth_gate import run_source_truth_gate  # noqa: E402
from scripts.ops.stages.stage_governed_execution_router import run_governed_execution_router  # noqa: E402
from scripts.ops.stages.stage_pdf_intel_preload import run_pdf_intel_preload  # noqa: E402
from scripts.ops.stages.stage_rich_context_shadow_store import run_rich_context_shadow_store  # noqa: E402
from scripts.ops.stages.stage_rich_context_preload import run_rich_context_preload  # noqa: E402


_SB_URL = resolve_supabase_url()
_SB_KEY = resolve_supabase_service_key()
_SB_HDRS = {
    "apikey": _SB_KEY,
    "Authorization": f"Bearer {_SB_KEY}",
    "Accept": "application/json",
}
_BHA_PERF_LOOKUP: dict[str, list[tuple[str, int | None]]] = {}
_DAY_RPDC_NAME_MAP: dict | None = None
_PIPELINE_SERVICE_NAME = "velo-prime-scoring"


def main():
    global _TG_DATE, _TG_NOTIFY_ENABLED
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-notify", action="store_true")
    parser.add_argument(
        "--no-runner-snapshots",
        action="store_true",
        help="Disable runner_prediction_snapshots writes. Verdict persistence is unaffected.",
    )
    parser.add_argument(
        "--verdicts-only",
        action="store_true",
        help=(
            "Persist velo_verdicts only — disables runner_prediction_snapshots writes "
            "and Telegram sends. Does not disable verdict persistence. Overridden by --dry-run."
        ),
    )
    parser.add_argument("--env-file", default=None)
    parser.add_argument(
        "--source",
        choices=["auto", "cache", "rp"],
        default=None,
        help="Racecard source: auto (default, tries cache→rp and fails closed), cache, rp",
    )
    parser.add_argument(
        "--allow-missing-pdfs",
        action="store_true",
        help=(
            "Bypass the scoring-readiness PDF-ingestion check for venues that "
            "genuinely have no RP PDFs today (e.g. US tracks). The passport "
            "(New Build feed) check is never overridable."
        ),
    )
    parser.add_argument(
        "--authorised-rescore-reason",
        default=None,
        metavar="INCIDENT_ID",
        help=(
            "Explicit, non-empty operator-governed override to rescore a date that "
            "already has a completed PASS run. Requires an incident ID or reason string. "
            "Every use is logged to an append-only artifact under "
            "data/reports/rescore_authorizations/ and never deletes/overwrites the prior "
            "run row(s). Default (omitted): fail closed, no rescore permitted."
        ),
    )
    args = parser.parse_args()
    if args.authorised_rescore_reason is not None and not args.authorised_rescore_reason.strip():
        print("[FAIL] --authorised-rescore-reason was passed but is empty — a non-empty incident ID/reason is required.")
        sys.exit(1)
    _modes = _resolve_persistence_modes(args)
    notify_enabled = _modes["telegram_enabled"]
    _bootstrap_runtime(env_file=args.env_file, notify=notify_enabled)
    date_tag = args.date.replace("-", "_") if args.date else TODAY
    date_str = date_tag.replace("_", "-")
    _display_date = datetime.strptime(date_str, "%Y-%m-%d").strftime("%d %b %Y")
    persistence_enabled = _modes["persistence_enabled"]
    runner_snapshots_enabled = _modes["runner_snapshots_enabled"]
    _TG_DATE = date_str
    _TG_NOTIFY_ENABLED = notify_enabled

    print(f"\nVELO PRIME RACE-DAY EXECUTION — {date_str}")
    print("=" * 60)

    _timer = _RuntimeTimer()

    # ── PREFLIGHT GATE ───────────────────────────────────────────────────────
    pf_result = run_preflight_gate(tg, notify_enabled, _gate, _timer)
    # ─────────────────────────────────────────────────────────────────────────

    # ── SCORING READINESS GATE ───────────────────────────────────────────────
    passport_ok, pdf_ok = run_scoring_readiness_gate(date_str, args.allow_missing_pdfs)
    # ─────────────────────────────────────────────────────────────────────────

    from app.services.velo_prime_service import persist_race_predictions, score_race_velo_prime
    from src.rpd import RPDv2Engine
    from src.velo.midprice_hunter import evaluate_and_log as _midprice_evaluate
    from src.velo.runner_snapshot_store import (
        build_run_id as _build_run_id,
        write_runner_snapshots as _write_runner_snapshots,
    )
    from src.velo.feature_audit import (
        detect_vp_flatline as _detect_vp_flatline,
        flatline_summary_for_run as _flatline_summary_for_run,
    )
    from src.velo.signal_stack import build_signal_stack_payload as _build_signal_stack
    _db_init = run_db_init(date_str, persistence_enabled, notify_enabled, args.authorised_rescore_reason, _gate, _timer)
    if _db_init.get("status") == "BLOCKED":
        return RunPrimeResult(
            status="BLOCKED",
            exit_code=1,
            date_str=date_str,
            notifications_enabled=notify_enabled,
            persistence_enabled=persistence_enabled,
        )
    db = _db_init["db"]
    run_id = _db_init["run_id"]
    run_open = _db_init["run_open"]

    # ── STEP 1: Load racecards (cache or direct API fetch) ────────────────────
    print("\nSTEP 1: Load racecards")
    raw_races, racecard_source = load_racecards(date_tag, date_str, source=args.source)
    races_with_runners = [r for r in raw_races if r.get("runners")]

    # ── SOURCE TRUTH HEADER + HARNESS GATE (S17) ─────────────────────────────
    _st_result = run_source_truth_gate(
        raw_races, racecard_source, date_str, date_tag, notify_enabled, persistence_enabled
    )
    if hasattr(_st_result, "status"):
        return _st_result  # BLOCKED
    commit_sha = _st_result["commit_sha"]
    _snapshot_run_id = _st_result["snapshot_run_id"]
    _canonical_source = _st_result["canonical_source"]
    _source_truth_result = _st_result["source_truth_result"]
    _source_truth_warnings = _st_result["source_truth_warnings"]
    notify_enabled = _st_result["notify_enabled"]
    _TG_NOTIFY_ENABLED = notify_enabled
    # ─────────────────────────────────────────────────────────────────────────

    print(f"  Source: {racecard_source}  races: {len(raw_races)}  with runners: {len(races_with_runners)}")
    _timer.mark("racecard_load", races=len(raw_races))
    _gate("racecard_load", "COMPLETED" if len(raw_races) >= 1 else "FAILED", races=len(raw_races))

    # ── RACECARD CACHE COMPLETENESS GATE (S18) ───────────────────────────────
    run_racecard_completeness_gate(raw_races, date_str, racecard_source, date_tag, _SB_URL, _SB_KEY)
    # ── END GATE ──────────────────────────────────────────────────────────────

    normalized = run_normalize_races(races_with_runners, _gate, _timer)

    # ── STEP 3: Score through score_race_velo_prime (S19) ────────────────────
    _scoring = run_prime_scoring_loop(
        normalized, date_str, date_tag, racecard_source, ROOT,
        db, persistence_enabled, _timer, commit_sha,
        _BHA_OR_DIFF_LOOKUP, _BHA_PERF_LOOKUP,
    )
    scored = _scoring["scored"]
    score_errors = _scoring["score_errors"]
    _race_timings = _scoring["_race_timings"]
    _spotlight_total = _scoring["_spotlight_total"]
    _rich_context_comment_eligible_total = _scoring["_rich_context_comment_eligible_total"]
    _pdf_intel_attached_total = _scoring["_pdf_intel_attached_total"]
    _flatlines = _scoring["_flatlines"]
    _rich_context_packets = _scoring["_rich_context_packets"]
    _rich_context_scores = _scoring["_rich_context_scores"]
    _rich_context_artifact = _scoring["_rich_context_artifact"]
    pdf_intel_cache = _scoring["pdf_intel_cache"]
    # ── Rich Context shadow store (S20) ──────────────────────────────────────
    run_rich_context_shadow_store(
        _rich_context_packets, _rich_context_comment_eligible_total,
        date_tag, commit_sha, ROOT, persistence_enabled, db,
    )

        # ── Official Handicap Ledger (S27) ─────────────────────────────────────────
    run_official_handicap_ledger(normalized, date_str, commit_sha, racecard_source, persistence_enabled, db, ROOT)
    # ── Rich Context challenger scores (S28) ───────────────────────────────────
    run_rich_context_overlay(_rich_context_scores, _rich_context_artifact, commit_sha, persistence_enabled, db)

    # ── Flatline summary (S29) ──────────────────────────────────────────────
    _flatline_summary = run_flatline_summary(_flatlines, scored, _flatline_summary_for_run)

    # ── Governed card summary (S30) ──────────────────────────────────────────
    exec_total = run_governed_card_summary(scored)

    # ── STEP 4: Persist (S31) ────────────────────────────────────────────────
    persist_ok, persist_fail, persist_map = run_step4_persist(
        scored, persistence_enabled, commit_sha, _gate, _timer, persist_race_predictions
    )

    # ── Gate 2: Feature degradation (S32) ───────────────────────────────────
    _degraded_components, _feature_degraded_banner = run_feature_degradation_gate(scored, _display_date)

    # ── STEP 5: Build Telegram output ─────────────────────────────────────────
    print("\nSTEP 5: Send to Telegram")
    run_step5_telegram(
        tg=tg,
        pf_result=pf_result,
        display_date=_display_date,
        racecard_source=racecard_source,
        feature_degraded_banner=_feature_degraded_banner,
        degraded_components=_degraded_components,
        notify_enabled=notify_enabled,
        pdf_intel_cache=pdf_intel_cache,
        scored=scored,
        normalized=normalized,
        persist_map=persist_map,
        persist_ok=persist_ok,
        persist_fail=persist_fail,
        score_errors=score_errors,
        raw_races=raw_races,
        date_str=date_str,
    )
    _timer.mark("telegram")
    _gate("telegram", "COMPLETED")

    # ── STEP 6: Local backup + runner snapshots + timing audit ───────────────
    run_step6_backup_and_timing(
        scored=scored,
        date_str=date_str,
        date_tag=date_tag,
        commit_sha=commit_sha,
        racecard_source=racecard_source,
        timer=_timer,
        gate=_gate,
        race_timings=_race_timings,
        spotlight_total=_spotlight_total,
        pdf_intel_attached_total=_pdf_intel_attached_total,
        flatline_summary=_flatline_summary,
        runner_snapshots_enabled=runner_snapshots_enabled,
        snapshot_run_id=_snapshot_run_id,
        db=db,
        write_runner_snapshots=_write_runner_snapshots,
    )

    # ── STEP 7: Count verification + observability + exit ─────────────────────
    return run_step7_counts_and_exit(
        scored=scored,
        raw_races=raw_races,
        races_with_runners=races_with_runners,
        normalized=normalized,
        persist_ok=persist_ok,
        persist_fail=persist_fail,
        score_errors=score_errors,
        persist_map=persist_map,
        flatline_summary=_flatline_summary,
        source_truth_result=_source_truth_result,
        source_truth_warnings=_source_truth_warnings,
        canonical_source=_canonical_source,
        persistence_enabled=persistence_enabled,
        notify_enabled=notify_enabled,
        date_str=date_str,
        date_tag=date_tag,
        display_date=_display_date,
        racecard_source=racecard_source,
        commit_sha=commit_sha,
        db=db,
        run_id=run_id,
        tg=tg,
        close_pipeline_run=_close_pipeline_run,
        emit_daily_truth_packet=_emit_daily_truth_packet,
        build_obs_packet=_build_obs_packet,
        write_obs_packet=_write_obs_packet,
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main().exit_code)
    except SystemExit:
        raise
    except Exception as exc:
        # ── HARNESS: best-effort observability on unhandled exception ─────────
        # This is an UNCONTROLLED exit path. We attempt to write an observability
        # packet but cannot guarantee it — the exception may have occurred before
        # date_str or commit_sha were resolved.
        # Classification: OBSERVABILITY_MANDATORY_ON_CONTROLLED_EXIT_PATHS
        # Controlled paths: PASS / FAIL / DEGRADED / BLOCKED
        # Uncontrolled path (here): best-effort only, no guarantee.
        try:
            from datetime import date as _exc_date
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
        _sb_url = resolve_supabase_url()
        _sb_key = resolve_supabase_service_key()
        active_run_id = (os.getenv("_ACTIVE_PIPELINE_RUN_ID") or "").strip()
        if active_run_id and _sb_url and _sb_key:
            try:
                from supabase import create_client as _sb_create

                _db = _sb_create(_sb_url, _sb_key)
                _close_pipeline_run(_db, active_run_id, "FAIL", 0, 0, str(exc))
            except Exception:
                import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_prime_today.py')
                pass
        raise
