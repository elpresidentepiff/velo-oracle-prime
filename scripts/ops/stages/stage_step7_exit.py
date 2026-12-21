"""MAIN-03: Step 7 count verification + observability + exit paths — extracted from run_prime_today.py by VELORIUM."""

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent.parent


def _send_pipeline_alert(text: str) -> None:
    """Send a Telegram alert for pipeline failures. Never raises."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print(f"[ALERT NO-TG]: {text[:120]}")
        return
    try:
        body = json.dumps({"chat_id": chat_id, "text": text[:4096]}).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        print(f"[ALERT TG FAIL]: {e}")

from scripts.ops.stages.stage_options import RunPrimeResult  # noqa: E402


def run_step7_counts_and_exit(
    *,
    # Pipeline counts
    scored: list,
    raw_races: list,
    races_with_runners: list,
    normalized: list,
    persist_ok: int,
    persist_fail: int,
    score_errors: list,
    persist_map: dict,
    # Observability inputs
    flatline_summary: dict,
    source_truth_result,
    source_truth_warnings: list,
    canonical_source: str,
    # Persistence state
    persistence_enabled: bool,
    notify_enabled: bool,
    # Run identity
    date_str: str,
    date_tag: str,
    display_date: str,
    racecard_source: str,
    commit_sha: str,
    # DB / pipeline run
    db,
    run_id: str,
    # Function references
    tg,
    close_pipeline_run,
    emit_daily_truth_packet,
    build_obs_packet,
    write_obs_packet,
) -> RunPrimeResult:
    """Step 7: Count verification, observability packet write, and exit."""

    if not persistence_enabled:
        # Step 4 counts logical successes without writing in dry-run mode.
        # Never close a run, overwrite a dated artifact, publish, or notify
        # on the strength of those logical counts.
        ok = bool(scored) and len(scored) == len(normalized) and not (persist_fail or score_errors)
        status = "PASS" if ok else "FAIL"
        print(f"DRY RUN {status} — {len(scored)}/{len(normalized)} races scored; no writes or publication")
        return RunPrimeResult(
            status=status,
            exit_code=0 if ok else 1,
            date_str=date_str,
            racecard_source=racecard_source,
            races_fetched=len(raw_races),
            races_normalized=len(normalized),
            races_scored=len(scored),
            persist_ok=0,
            persist_fail=0,
            score_errors=len(score_errors),
            notifications_enabled=False,
            persistence_enabled=False,
        )

    # ── STEP 7: Verify counts ─────────────────────────────────────────────────
    print("\nSTEP 7: Count verification")
    print(f"  Races fetched:    {len(raw_races)}")
    print(f"  With runners:     {len(races_with_runners)}")
    print(f"  Normalized:       {len(normalized)}")
    print(f"  Scored by PRIME:  {len(scored)}")
    print(f"  Persisted (OK):   {persist_ok}")
    print(f"  Persisted (FAIL): {persist_fail}")
    print(f"  Score errors:     {len(score_errors)}")

    total_runners = sum(len(race.get("runners") or []) for race, _, _t, _r in scored)

    # ── HARNESS: Observability packet builder ─────────────────────────────────
    def _build_and_write_obs(final_status: str) -> None:
        """Build and write the observability packet for this run. Never raises."""
        try:
            _fl = flatline_summary or {}
            _fl_pct = _fl.get("flatline_pct", 0.0) if _fl else 0.0
            if _fl_pct > 0.5:
                _fh = "DEGRADED_FLATLINE"
            elif _fl_pct > 0.2:
                _fh = "PARTIAL_FLATLINE"
            elif source_truth_result.degraded:
                _fh = "DEGRADED_RP_MERGED"
            else:
                _fh = "HEALTHY"
            _obs_warnings = list(source_truth_warnings)
            if _fl_pct > 0.2:
                _obs_warnings.append(
                    f"RP_FEATURE_FLATLINE: {_fl.get('flatline_count', 0)}/{_fl.get('total_races', 0)} races "
                    f"({_fl_pct:.1%}) — {_fl.get('fully_uniform_count', 0)} fully uniform"
                )
            if score_errors:
                _obs_warnings.append(f"{len(score_errors)} score error(s) in this run")
            _learning_gate = (
                "BLOCKED_DEGRADED_SOURCE" if source_truth_result.degraded
                else ("BLOCKED_FAIL" if final_status == "FAIL" else "ELIGIBLE")
            )
            _obs = build_obs_packet(
                date_str=date_str,
                source_truth=canonical_source,
                feature_health=_fh,
                active_formula=f"sqpe_v17 | {canonical_source}",
                excluded_live_components=[],
                race_scoring_coverage_pct=float(len(scored)) / max(len(normalized), 1) * 100,
                persistence_status="OK" if persist_ok > 0 else "FAIL",
                supabase_write_attempt_success=(persist_ok > 0 and persistence_enabled),
                decision_tier_status=final_status,
                learning_gate=_learning_gate,
                next_safe_command="python scripts/ops/velo_session_start_check.py",
                races_processed=len(scored),
                runners_processed=total_runners,
                warnings=_obs_warnings,
                gate_fires={
                    "gate_2_flatline_fires": _fl_pct > 0.5,
                    "gate_5_rpdc_warn_fires": len(scored) < len(normalized),
                    "gate_6_learning_blocked": source_truth_result.degraded or final_status == "FAIL",
                    "gate_source_unknown_block": False,
                },
                extra={
                    "git_commit_sha": commit_sha,
                    "racecard_source_raw": racecard_source,
                    "persist_ok": persist_ok,
                    "persist_fail": persist_fail,
                    "score_errors": len(score_errors),
                    "flatline_summary": _fl,
                },
            )
            write_obs_packet(_obs)
        except Exception as _obs_exc:
            print(f"  [HARNESS WARN] Observability packet write failed: {_obs_exc}")

    # ── Exit paths ────────────────────────────────────────────────────────────
    if (persist_fail > 0 and persist_ok == 0) or (persistence_enabled and (persist_ok <= 0 or total_runners <= 0)):
        err_summary = (
            f"{persist_fail} persist failures, {len(score_errors)} score errors; "
            f"persisted races={persist_ok}, runners={total_runners}"
        )
        close_pipeline_run(db, run_id, "FAIL", persist_ok, total_runners, err_summary)
        if persistence_enabled:
            emit_daily_truth_packet(date_str, repair_local_archive=True)
        _build_and_write_obs("FAIL")
        print(f"\nFAIL — 0/{len(normalized)} races in velo_verdicts")
        tg(
            f"VELO ALERT — FAIL — {display_date}\n"
            f"Persist failures: {persist_fail}\n"
            f"Score errors:     {len(score_errors)}\n"
            f"Races in DB:      0 / {len(normalized)}\n"
            f"Status:           FAIL — investigate immediately"
        )
        if score_errors:
            for race, err in score_errors[:5]:
                print(f"  SCORE ERROR: {race.get('course')} {race.get('off_time')} — {err[:100]}")
        return RunPrimeResult(
            status="FAIL",
            exit_code=1,
            date_str=date_str,
            racecard_source=racecard_source,
            races_fetched=len(raw_races),
            races_normalized=len(normalized),
            races_scored=len(scored),
            persist_ok=persist_ok,
            persist_fail=persist_fail,
            score_errors=len(score_errors),
            notifications_enabled=notify_enabled,
            persistence_enabled=persistence_enabled,
        )

    elif persist_fail > 0:
        err_summary = f"{persist_fail} persist failures, {len(score_errors)} score errors"
        close_pipeline_run(db, run_id, "DEGRADED", persist_ok, total_runners, err_summary)
        if persistence_enabled:
            emit_daily_truth_packet(date_str, repair_local_archive=True)
        _build_and_write_obs("DEGRADED")
        print(f"\nDEGRADED — {persist_ok}/{len(normalized)} races in velo_verdicts ({persist_fail} failed)")
        tg(
            f"VELO ALERT — DEGRADED — {display_date}\n"
            f"Persist failures: {persist_fail}\n"
            f"Score errors:     {len(score_errors)}\n"
            f"Races in DB:      {persist_ok} / {len(normalized)}\n"
            f"Status:           DEGRADED — partial truth only"
        )
        if score_errors:
            for race, err in score_errors[:5]:
                print(f"  SCORE ERROR: {race.get('course')} {race.get('off_time')} — {err[:100]}")
        return RunPrimeResult(
            status="DEGRADED",
            exit_code=1,
            date_str=date_str,
            racecard_source=racecard_source,
            races_fetched=len(raw_races),
            races_normalized=len(normalized),
            races_scored=len(scored),
            persist_ok=persist_ok,
            persist_fail=persist_fail,
            score_errors=len(score_errors),
            notifications_enabled=notify_enabled,
            persistence_enabled=persistence_enabled,
        )

    else:
        close_pipeline_run(db, run_id, "PASS", persist_ok, total_runners)
        if persistence_enabled:
            emit_daily_truth_packet(date_str, repair_local_archive=True)
        _build_and_write_obs("PASS")
        print(f"\nPASS — {persist_ok}/{len(normalized)} races in velo_verdicts")
        if persist_ok > 0:
            print(f"  SUPABASE WRITE-PROOF REPORT — {display_date}")
            print(f"  {'-' * 45}")
            for rid, ok in persist_map.items():
                if ok:
                    print(f"  ✓ {rid}")
            print(f"  {'-' * 45}")
            print(f"  Total verified writes: {persist_ok}")

        # ── Auto-update: New Build card feed + two-lane score + dashboard ────
        _py = sys.executable
        _date_tag_norm = date_str.replace("-", "_")
        _rc_path = ROOT / "data" / f"racecards_{_date_tag_norm}_standard.json"
        _nb_env = {**os.environ, "PYTHONPATH": str(ROOT)}

        try:
            _nb_cmd = [_py, str(ROOT / "scripts/ops/new_build_current_card_feed.py"), "--execute"]
            if _rc_path.exists():
                _nb_cmd += ["--racecard-path", str(_rc_path)]
            _r = subprocess.run(
                _nb_cmd,
                capture_output=True, text=True, cwd=str(ROOT), env=_nb_env,
            )
            if _r.returncode == 0:
                print("  New Build card feed: OK")
            else:
                print(f"  [WARN] New Build card feed failed (non-fatal): {_r.stderr[-200:]}")
        except Exception as _e:
            print(f"  [WARN] New Build card feed error (non-fatal): {_e}")

        try:
            _r = subprocess.run(
                [_py, str(ROOT / "scripts/ops/new_build_two_lane_score.py"),
                 "--date", date_str, "--execute"],
                capture_output=True, text=True, cwd=str(ROOT), env=_nb_env,
            )
            if _r.returncode == 0:
                _nb_line = [l for l in _r.stdout.splitlines() if "Races scored" in l]
                print(f"  New Build two-lane: OK{(' — ' + _nb_line[0].strip()) if _nb_line else ''}")
            else:
                print(f"  [WARN] New Build two-lane failed (non-fatal): {_r.stderr[-200:]}")
        except Exception as _e:
            print(f"  [WARN] New Build two-lane error (non-fatal): {_e}")

        try:
            from publish_daily_predictions_to_dashboard import publish as _publish_dashboard
            _dash = _publish_dashboard(date_str)
            _dash_races = _dash.get('races_found', 0)
            print(f"  Dashboard: {_dash_races} races published → {_dash.get('destination_table_or_api', '')}")
            if _dash_races == 0:
                _dash_err_msg = f"[VELO ALERT] Dashboard publish 0 races for {date_str} — check publish_daily_predictions_to_dashboard.py"
                print(f"  [ALERT] {_dash_err_msg}")
                _send_pipeline_alert(_dash_err_msg)
        except Exception as _dash_err:
            _dash_err_msg = f"[VELO ALERT] Dashboard auto-publish FAILED for {date_str}: {_dash_err}"
            print(f"  [ALERT] Dashboard publish failed: {_dash_err}")
            _send_pipeline_alert(_dash_err_msg)

        return RunPrimeResult(
            status="PASS",
            exit_code=0,
            date_str=date_str,
            racecard_source=racecard_source,
            races_fetched=len(raw_races),
            races_normalized=len(normalized),
            races_scored=len(scored),
            persist_ok=persist_ok,
            persist_fail=persist_fail,
            score_errors=len(score_errors),
            notifications_enabled=notify_enabled,
            persistence_enabled=persistence_enabled,
        )
