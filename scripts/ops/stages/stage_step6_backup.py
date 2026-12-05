"""MAIN-02: Step 6 local backup + runner snapshots + timing audit — extracted from run_prime_today.py by VELORIUM."""

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent.parent


def run_step6_backup_and_timing(
    *,
    scored: list,
    date_str: str,
    date_tag: str,
    commit_sha: str,
    racecard_source: str,
    timer,
    gate,
    race_timings: list,
    spotlight_total: int,
    pdf_intel_attached_total: int,
    flatline_summary: dict,
    runner_snapshots_enabled: bool,
    snapshot_run_id: str,
    db,
    write_runner_snapshots,
) -> None:
    """Step 6: Save local JSON backup, runner snapshots, and timing audit."""

    # ── STEP 6: Save local JSON (backup only — NOT system of record) ──────────
    try:
        out_path = ROOT / "data" / f"velo_prime_verdicts_{date_tag}.json"
        results_out = []
        for race, preds, tier, _reasons in scored:
            results_out.append(
                {
                    "race_id": race.get("race_id"),
                    "course": race.get("course"),
                    "off_time": race.get("off_time"),
                    "race_name": race.get("race_name"),
                    "scored": len(preds),
                    "tier": tier,
                    "top": preds[0] if preds else {},
                    "signal_stack": preds[0].get("signal_stack") if preds else None,
                }
            )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(results_out, indent=2, default=str))
        print(f"\nLocal backup: {out_path.name} (NOT system of record)")
    except Exception as e:
        print(f"\nLocal backup skipped: {e}")
    timer.mark("local_backup")
    gate("local_backup", "COMPLETED")

    # ── RUNNER SNAPSHOT STORE (Issue #80) ─────────────────────────────────────
    # STORAGE ONLY — never alters scoring, routing, or execution.
    # SIGMA-28B: disabled via --verdicts-only / --no-runner-snapshots means
    # write_runner_snapshots() is never called (it always writes local JSONL).
    if runner_snapshots_enabled:
        try:
            _snapshot_n = write_runner_snapshots(
                scored=scored,
                date_str=date_str,
                date_tag=date_tag,
                run_id=snapshot_run_id,
                supabase_client=db,
            )
            print(f"\nRUNNER SNAPSHOTS: {_snapshot_n} rows → runner_snapshots_{date_tag}_{snapshot_run_id}.jsonl")
        except Exception as _snap_exc:
            print(f"\nRunner snapshot write skipped: {_snap_exc}")
    else:
        print("\nRUNNER SNAPSHOTS: skipped by --verdicts-only/--no-runner-snapshots")
    timer.mark("runner_snapshots", races=len(scored), runners=sum(len(p) for _, p, _, _ in scored))
    gate("runner_snapshots", "COMPLETED")

    # ── TIMING AUDIT ──────────────────────────────────────────────────────────
    try:
        _timing_out = ROOT / "data" / "timing_audit" / f"runtime_timing_audit_{date_tag}.json"
        _timing_payload = timer.to_dict(
            date=date_str,
            commit_sha=commit_sha,
            source=racecard_source,
            race_timings=race_timings,
            spotlight_total=spotlight_total,
            pdf_intel_total=pdf_intel_attached_total,
        )
        _timing_payload["flatline_summary"] = flatline_summary
        _timing_out.parent.mkdir(parents=True, exist_ok=True)
        _timing_out.write_text(json.dumps(_timing_payload, indent=2, default=str))
        print(f"\nTIMING AUDIT: {_timing_out.name}")
        print(f"  total_runtime_sec       : {_timing_payload['total_runtime_sec']:.3f}s")
        print(f"  spotlight_runners_parsed: {_timing_payload['spotlight_runners_parsed']}")
        print(f"  pdf_intel_attached      : {_timing_payload['pdf_intel_runners_attached']}")
        for _s in _timing_payload["stages"]:
            _note = f"  [{_s['notes']}]" if _s.get("notes") else ""
            print(f"  {_s['stage']:<22s}: {_s['duration_sec']:>8.3f}s  races={_s['races']}  runners={_s['runners']}{_note}")
    except Exception as _timing_exc:
        print(f"\nTiming audit write skipped: {_timing_exc}")
