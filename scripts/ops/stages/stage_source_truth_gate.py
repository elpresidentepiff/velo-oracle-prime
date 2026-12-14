"""
S17 — Source truth header + harness gate.
Returns a dict on success, or RunPrimeResult(status=BLOCKED) on SOURCE_UNKNOWN_BLOCK.
Caller must check result["blocked"] before proceeding.
"""
from __future__ import annotations
import warnings as _warnings
from typing import Union


def run_source_truth_gate(
    raw_races: list,
    racecard_source: str,
    date_str: str,
    date_tag: str,
    notify_enabled: bool,
    persistence_enabled: bool,
) -> Union[dict, object]:
    from runtime_truth_support import get_commit_sha
    from src.velo.runner_snapshot_store import build_run_id as _build_run_id
    from src.velo.source_truth_enforcer import (
        SourceTruthBlockError as _SourceTruthBlockError,
        SourceTruthDegradedWarning as _SourceTruthDegradedWarning,
        enforce_source_truth as _enforce_source_truth,
    )
    from write_velo_run_observability import (
        build_observability_packet as _build_obs_packet,
        write_observability_packet as _write_obs_packet,
    )
    from scripts.ops.stages.stage_options import RunPrimeResult

    # ── SOURCE TRUTH HEADER ───────────────────────────────────────────────────
    loaded_dates: set[str] = set()
    for r in raw_races:
        d = r.get("date") or r.get("race_date") or r.get("off_dt", "")[:10]
        if d:
            loaded_dates.add(d)
    loaded_date_str = ", ".join(sorted(loaded_dates)) if loaded_dates else "unknown"
    date_mismatch = loaded_dates and date_str not in loaded_dates
    is_live = racecard_source == "rp_merged"
    live_label = {"cache": "CACHE", "rp_merged": "RP_MERGED"}.get(racecard_source, racecard_source.upper())
    commit_sha = get_commit_sha()
    snapshot_run_id = _build_run_id(date_tag, commit_sha)

    print(f"\n{'=' * 60}")
    print("  SOURCE TRUTH HEADER")
    print(f"  requested_date : {date_str}")
    print(f"  loaded_date(s) : {loaded_date_str}")
    print(f"  source         : {live_label} ({racecard_source})")
    print(f"  commit_sha     : {commit_sha}")
    print("  router_version : ProductRouter v1 (live-safe)")
    if date_mismatch:
        print(f"  ⚠ DATE MISMATCH — loaded card is NOT for {date_str}")
        print("  ⚠ This is a cache/stale fetch. Marking output NON-LIVE.")
    elif not is_live:
        print("  ℹ Source = CACHE. Card date matches request.")
    else:
        print("  ✓ Source = authenticated Racing Post evidence. Card date matches request.")
    print(f"{'=' * 60}\n")

    if date_mismatch and notify_enabled:
        print("  TELEGRAM SUPPRESSED — date mismatch, would send stale card as live")
        notify_enabled = False

    # ── HARNESS GATE: Source Truth Enforcement ─────────────────────────────────
    print("\n  HARNESS: Source truth enforcement")
    source_truth_warnings: list[str] = []
    try:
        with _warnings.catch_warnings(record=True) as _caught_warnings:
            _warnings.simplefilter("always")
            source_truth_result = _enforce_source_truth(
                racecard_source, races=raw_races, raise_on_block=True
            )
        for _w in _caught_warnings:
            if issubclass(_w.category, _SourceTruthDegradedWarning):
                source_truth_warnings.append(str(_w.message))
                print(f"  [HARNESS WARN] {_w.message}")
    except _SourceTruthBlockError as _block_err:
        print(f"\n  [HARNESS BLOCK] SOURCE_UNKNOWN_BLOCK: {_block_err}")
        obs_block = _build_obs_packet(
            date_str=date_str,
            source_truth="SOURCE_UNKNOWN_BLOCK",
            feature_health="BLOCKED",
            active_formula="BLOCKED_BEFORE_SCORING",
            excluded_live_components=[],
            race_scoring_coverage_pct=0.0,
            persistence_status="BLOCKED",
            supabase_write_attempt_success=False,
            decision_tier_status="BLOCKED",
            learning_gate="BLOCKED_SOURCE_UNKNOWN",
            next_safe_command="python scripts/ops/velo_session_start_check.py",
            races_processed=0,
            runners_processed=0,
            warnings=[str(_block_err)],
            gate_fires={"gate_source_unknown_block": True},
            extra={"git_commit_sha": commit_sha, "racecard_source_raw": racecard_source},
        )
        if persistence_enabled:
            _write_obs_packet(obs_block)
        return RunPrimeResult(
            status="BLOCKED",
            exit_code=1,
            date_str=date_str,
            racecard_source=racecard_source,
            notifications_enabled=notify_enabled,
            persistence_enabled=persistence_enabled,
        )

    canonical_source = source_truth_result.canonical_label
    print(f"  source_truth_canonical : {canonical_source}")
    if source_truth_result.degraded:
        print("  [HARNESS WARN] RP_MERGED_DEGRADED — feature degradation active, learning will be blocked")

    return {
        "commit_sha": commit_sha,
        "snapshot_run_id": snapshot_run_id,
        "canonical_source": canonical_source,
        "source_truth_result": source_truth_result,
        "source_truth_warnings": source_truth_warnings,
        "notify_enabled": notify_enabled,
    }
