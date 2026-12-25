#!/usr/bin/env python3
"""
run_full_raceday_eod.py — THE ONE EOD COMMAND

Companion to run_full_raceday.py, which covers the morning half (Steps
1-9.6: capture, RPDC, live scoring, paper intelligence overlays). This
script covers the evening half: capture race results, reconcile
predictions against them (sigma), and run the full learning loop.

This is not a new/competing orchestrator -- it codifies the exact command
sequence that was run BY HAND, successfully, twice this week
(2026-07-24), reusing every existing proven component unchanged. See
THE_ONE_TRUTH.md Steps 10A-20 and docs/current/ONE_TRUTH.md's Step 12B
(run_multimodel_sigma.py) for the documented reference sequence this
mirrors.

SAFETY NOTE (learned the hard way, 2026-07-24): unlike the morning
overlays in run_full_raceday.py (which silently degrade if rerun after
results exist), every step in THIS script is naturally post-results and
proven idempotent-safe to rerun on the same date -- sigma/ledger writes
dedupe by (date, race_id) or equivalent keys, and
nightly_eod_learning_runner.py explicitly reports PASS_IDEMPOTENT on a
second run. Still: no step here should be assumed safe against a NEW,
unfamiliar date without checking its own idempotence story first.

Usage:
    PYTHONPATH=. venv/bin/python scripts/ops/run_full_raceday_eod.py --date 2026-07-24 --execute
    PYTHONPATH=. venv/bin/python scripts/ops/run_full_raceday_eod.py --date 2026-07-24 --execute --skip-results-capture

USE venv/bin/python, NOT bare `python` (corrected 2026-08-02). Every step is
spawned with sys.executable, so the interpreter you launch with is the one the
capture steps get. Two Playwright installs exist on this machine with different
bundled Firefox builds: the venv has firefox-1532, which owns the RP browser
profile; the system python has firefox-1522, which refuses the profile with
"This profile was last used with a newer version of this application". The
session probe reports that as a plain FAIL, so a wrong-interpreter launch looks
exactly like a logged-out session and sends you off re-running init-login on a
session that was healthy all along.
        (use --skip-results-capture if data/results/rp_results_{date}.json already exists
        and only the sigma/learning chain needs to run)

No live staking. No model training. No promotion.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
# One profile, defined once.
#
# This file used to declare its own path, pointing at
# racing_post_account_firefox while the collector, the session probe and every
# manual init-login all defaulted to racing_post_account. So the operator could
# log in, the probe could report PASS, and this script would still abort with
# "RP browser session is not logged in" - because it was asking a different
# directory. That is exactly what happened on 2026-09-01: a good login, a green
# probe, and the 07:00 run dead in 22 seconds against a profile nobody uses.
#
# Importing the collector's default means there is no second copy to drift.
from scripts.ops.racing_post_account_collector import DEFAULT_PROFILE_DIR as FIREFOX_PROFILE
from scripts.ops.eod_replay_hold import HELD_EOD_DATES


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _daily_artifact_persist_command(date: str, *, include_passports: bool) -> list[str]:
    kinds = ["council", "mission", "ledger", "reports"]
    if include_passports:
        kinds.append("passports")
    command = [PY, "scripts/ops/persist_daily_artifacts.py"]
    for kind in kinds:
        command.extend(["--kind", kind])
    command.extend(["--date", date, "--execute"])
    return command


def eod_exit_code(results: list[dict], integrity_returncode: int) -> int:
    """0 only if every critical step passed AND the integrity/learning-chain check passed."""
    return 0 if all(r["ok"] or not r["critical"] for r in results) and integrity_returncode == 0 else 1


def run(label: str, cmd: list[str], *, critical: bool, results: list[dict]) -> bool:
    print(f"\n{'='*70}\n{label}\n{'='*70}")
    print("  $ " + " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(ROOT), env={"PYTHONPATH": "."} | os.environ.copy())
    ok = proc.returncode == 0
    results.append({"step": label, "cmd": cmd, "returncode": proc.returncode, "ok": ok, "critical": critical})
    if not ok:
        print(f"  [{'CRITICAL FAIL' if critical else 'NON-CRITICAL FAIL'}] {label} exited {proc.returncode}")
        if critical:
            print("\nSTOPPING — critical step failed. Fix and rerun (safe to resume with --skip-results-capture if results are already captured).")
    return ok


def run_capture_stdout(label: str, cmd: list[str], out_path: Path, *, critical: bool, results: list[dict]) -> bool:
    """Same as run(), but for steps that only print to stdout and need their
    output redirected to a file (vp30_operator_card.py does not write its
    own output file -- this matches the manual `> file.md` redirect used
    when this sequence was run by hand this week)."""
    print(f"\n{'='*70}\n{label}\n{'='*70}")
    print("  $ " + " ".join(cmd) + f" > {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        proc = subprocess.run(cmd, cwd=str(ROOT), env={"PYTHONPATH": "."} | os.environ.copy(), stdout=f, stderr=subprocess.STDOUT)
    ok = proc.returncode == 0
    results.append({"step": label, "cmd": cmd, "returncode": proc.returncode, "ok": ok, "critical": critical})
    if not ok:
        print(f"  [{'CRITICAL FAIL' if critical else 'NON-CRITICAL FAIL'}] {label} exited {proc.returncode}")
        if critical:
            print("\nSTOPPING — critical step failed.")
    return ok


def rp_session_healthy() -> bool:
    try:
        sys.path.insert(0, str(ROOT))
        from scripts.ops.check_rp_session_health import probe
        result = probe(FIREFOX_PROFILE, timeout_s=15)
        return result["status"] == "PASS"
    except Exception as e:
        print(f"  [WARN] Session health probe itself failed: {e}")
        return False


def rp_session_autoheal() -> bool:
    """Try to sign the profile back in before giving up on the day.

    The session probe was wired in to stop a dead login being discovered
    mid-scrape. It did that -- and then became the thing that cancelled the
    day, because the only cure was a human at a keyboard and both scheduled
    runs fire while nobody is watching. Healing is strictly better than
    blocking: on no credentials, or a failed sign-in, this returns False and
    the caller prints the same manual instructions it always did.
    """
    try:
        sys.path.insert(0, str(ROOT))
        from scripts.ops.racing_post_account_collector import auto_login
        result = auto_login(FIREFOX_PROFILE, execute=True)
    except Exception as e:
        print(f"  [WARN] Auto-login raised: {type(e).__name__}: {e}")
        return False
    status = result.get("status")
    if status == "PASS":
        print("  [OK] Auto-login succeeded — session restored.")
        return True
    if status == "SKIPPED_NO_CREDENTIALS":
        print("  [INFO] No RP_EMAIL/RP_PASSWORD in .env — cannot self-heal.")
    else:
        print(f"  [WARN] Auto-login did not restore the session: {result.get('reason') or status}")
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--execute", action="store_true", required=True, help="Required — this runs real captures, sigma, and learning writes.")
    parser.add_argument("--skip-results-capture", action="store_true", help="Skip results capture (assumes data/results/rp_results_{date}.json already exists)")
    parser.add_argument("--skip-passport-refresh", action="store_true",
                        help="Skip Step 21 (passport bank refresh). The refresh is a ~500-URL "
                             "scrape that runs after learning has already completed.")
    parser.add_argument(
        "--no-notify",
        action="store_true",
        help="Suppress Telegram notifications in child steps that support it.",
    )
    parser.add_argument("--passport-batch-limit", type=int, default=500,
                        help="Max horse profiles to queue for Step 21 (default 500, matching "
                             "build_rp_passport_bank_queue.py's own default).")
    args = parser.parse_args()

    date = args.date
    if date in HELD_EOD_DATES:
        print(f"EOD_REPLAY_HELD:{date}: isolated learning review required")
        return 1
    date_tag = date.replace("-", "_")
    results: list[dict] = []

    print(f"RUN_FULL_RACEDAY_EOD — {date} — started {_utc_now()}")

    results_path = ROOT / "data" / "results" / f"rp_results_{date_tag}.json"

    # ── Steps 10A-11: capture and parse race results ─────────────────────
    if args.skip_results_capture or results_path.exists():
        print(f"\n[SKIP] Results capture — {results_path} already exists.")
    else:
        print("\nPre-flight: RP session health check...")
        if not rp_session_healthy():
            print("  [WARN] Session logged out — attempting auto-login...")
            if not rp_session_autoheal():
                print(
                    "\n[BLOCKED] RP browser session is not logged in. Live capture will fail.\n"
                    "Fix: set RP_EMAIL and RP_PASSWORD in .env so this heals itself, or\n"
                    "interactively run\n"
                    f"  python scripts/ops/racing_post_account_collector.py init-login "
                    f"--profile-dir {FIREFOX_PROFILE} --execute --wait-seconds 90\n"
                    "then rerun this script. Aborting before wasting a capture attempt."
                )
                return 1
        print("  [OK] Session logged in.")

        if not run(
            "Step 10A: Build RP results URL list",
            [PY, "scripts/ops/build_rp_results_url_list.py", "--date", date, "--execute"],
            critical=True, results=results,
        ):
            return 1

        url_list = ROOT / "data" / "racing_post_url_lists" / f"rp_results_{date}.txt"
        if not run(
            "Step 10B: Capture race result pages",
            [PY, "scripts/ops/racing_post_account_collector.py", "capture",
             "--url-list", str(url_list), "--date", f"rp-results-{date}",
             "--profile-dir", str(FIREFOX_PROFILE), "--execute"],
            critical=True, results=results,
        ):
            return 1

        if not run(
            "Step 11: Parse race result captures",
            [PY, "scripts/ops/parse_rp_results_capture.py",
             "--date", date, "--capture-date", f"rp-results-{date}", "--execute"],
            critical=True, results=results,
        ):
            return 1

    # ── Step 11B: evaluate the frozen WIN/PLACE/LONGSHOT card ────────────
    # The three-option card is BUILT in the morning (run_full_raceday.py Step
    # 9.6), pre-race, so its role_metrics are all zero by construction. Nothing
    # in this orchestrator ever joined it to results, so sigma's
    # three_option_tracking reported WIN/PLACE/LONGSHOT n=0 every single day —
    # on 2026-09-01 that hid a LONGSHOT lane that went 4/39 at 15.0/12.0/11.0/
    # 10.0 for +9.00pts (ROI +23.1%), the only profitable lane of the day.
    # Must run after Step 11 (results parsed) and before Step 12 (sigma reads
    # the evaluation output).
    run(
        "Step 11B: Old VELO role evaluation (WIN/PLACE/LONGSHOT)",
        [PY, "scripts/ops/evaluate_old_velo_three_option_card.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 12: reconcile predictions vs results (sigma) ────────────────
    # Exit code 2 = completeness gate blocked (partial results); diagnostic
    # artifact is written but learning is skipped for that run. Treat as
    # non-critical so Steps 13+ (learning, council, MC) still execute.
    sigma_command = [PY, "scripts/ops/run_results_sigma.py", "--date", date, "--source", "cache"]
    if args.no_notify:
        sigma_command.append("--no-notify")
    _sigma_ok = run(
        "Step 12: Results + sigma reconciliation",
        sigma_command,
        critical=False, results=results,
    )
    if not _sigma_ok:
        # Check if it was a completeness-gate block (exit 2) vs a hard crash
        _last = results[-1] if results else {}
        if _last.get("returncode") == 2:
            print("  [WARN] Sigma completeness gate blocked — diagnostic artifact written, learning skipped for today.")
            print("  [WARN] Rerun manually when full results are available: scripts/ops/run_results_sigma.py --date", date)
        else:
            print("  [WARN] Sigma failed — continuing to learning steps. Investigate sigma logs.")

    # ── Step 12B: multi-model sigma (Old VELO / No-RPR / New Build / Champion) ──
    run(
        "Step 12B: Multi-model sigma",
        [PY, "scripts/ops/run_multimodel_sigma.py", "--date", date, "--execute"],
        critical=False, results=results,
    )

    # ── Step 12C: place stack shadow (settles the place leg) ─────────────
    # Every other lane in this orchestrator is scored on the win market. The
    # place signal stacks were therefore carrying evidence from 20-46 selection
    # samples that nobody could check — ELITE was documented at "Frame=100%,
    # E/W 1/4 ROI +170%" and measures 64.1% frame, -9.13% place ROI over 248.
    # This settles the place leg at industry terms and accumulates a forward
    # ledger, and asserts each signal's firing rate against its calibration so
    # a dead threshold cannot sit unnoticed the way MDS_HIGH did at 0.20%.
    run(
        "Step 12C: Place stack shadow (place-leg settlement)",
        [PY, "scripts/ops/run_place_stack_shadow.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 13: write run history (feeds tomorrow's RPDC) ───────────────
    run(
        "Step 13: Ingest results to horse runs",
        [PY, "scripts/ops/ingest_results_to_horse_runs.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 13B: RPDC tag evidence settlement (shadow only) ──────────────
    # Reads the pre-race tag ledger and compares each tag only with settled
    # non-tag runners from the same races.  This is a descriptive research
    # report; it has no Prime, promotion, routing, or execution authority.
    run(
        "Step 13B: RPDC tag matched-control shadow",
        [PY, "scripts/ops/evaluate_rpdc_tag_matched_controls.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 13C: cumulative RPDC tag scorecard (shadow only) ─────────────
    # Adds the new daily report once to previously persisted reports, never
    # retags historical runners. This runs before Step 22 so the current
    # report is included rather than waiting until tomorrow.
    run(
        "Step 13C: RPDC tag cumulative matched-control shadow",
        [PY, "scripts/ops/build_rpdc_tag_cumulative_scorecard.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 13D: Horse Journey evidence settlement (shadow only) ─────────
    # Reads append-only Journey facts, but admits a packet only when its
    # capture timestamp is strictly before the recorded race off time. It
    # compares tags only with eligible same-race peers and cannot change
    # Prime, learning, promotion, routing, execution, or staking.
    run(
        "Step 13D: Horse Journey matched-control shadow",
        [PY, "scripts/ops/evaluate_horse_journey_matched_controls.py", "--date", date],
        critical=False, results=results,
    )

    run(
        "Step 13E: Horse Journey cumulative matched-control shadow",
        [PY, "scripts/ops/build_horse_journey_cumulative_scorecard.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 14: rebuild sigma retrieval corpus ───────────────────────────
    # dump_sigma_audits.py refreshes data/sigma_audits_dump.json from
    # Supabase first -- build_sigma_retrieval_corpus.py's freshness gate
    # rejects a stale dump (root-caused 2026-07-24: the corpus builder
    # silently used a 6-day-stale local dump and failed its own
    # --require-through-date check until this was run first).
    run(
        "Step 14a: Refresh sigma audits dump",
        [PY, "scripts/ops/dump_sigma_audits.py"],
        critical=False, results=results,
    )
    run(
        "Step 14b: Rebuild sigma retrieval corpus",
        [PY, "scripts/ops/build_sigma_retrieval_corpus.py", "--require-through-date", date],
        critical=False, results=results,
    )

    # ── Step 14c: hydrate the run-observability packet ────────────────────
    # Mission Control takes source_truth ONLY from the local
    # data/velo_run_observability_{date}_*.json packet (law: never by default).
    # When Railway does the daily scoring that packet is written on an
    # ephemeral container and survives only in Supabase velo_report_artifacts,
    # so without this step source_truth=UNKNOWN, the council returns
    # EVIDENCE_INCOMPLETE (16b exits 1) and Steps 20/20F refuse to run.
    # Root-caused 2026-12-22: every night 2026-12-19..22. Read-only.
    run(
        "Step 14c: Hydrate run-observability packet from Supabase",
        [PY, "scripts/ops/sync_observability_from_supabase.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 14d: rebuild the daily run-truth packet locally ──────────────
    # Mission Control's run_truth reads data/velo_daily_run_truth_{date}.json
    # (DAILY_RUN_TRUTH_MISSING -> GATE_PIPELINE_TRUTH_MISSING keeps the
    # learning gate BLOCKED). Railway writes it on an ephemeral container, so
    # rebuild it here from Supabase (read-only; no Telegram without
    # --notify-on-alert). Same root cause as Step 14c, 2026-12-19..22.
    run(
        "Step 14d: Rebuild daily run-truth packet",
        [PY, "scripts/ops/velo_daily_run_truth_watchdog.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 15: refresh Mission Control gate status ──────────────────────
    run(
        "Step 15: Update Mission Control",
        [PY, "scripts/ops/update_mission_control.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 16a: VP30 operator card ──────────────────────────────────────
    vp30_ok = run_capture_stdout(
        "Step 16a: VP30 operator card",
        [PY, "scripts/audit/vp30_operator_card.py", "--date", date],
        ROOT / "data" / f"vp30_operator_card_{date}.md",
        critical=False, results=results,
    )

    # ── Step 16b: LLM Council tribunal ────────────────────────────────────
    council_ok = run(
        "Step 16b: VELO Council",
        [PY, "scripts/audit/run_velo_council.py", "--date", date]
        + ([] if vp30_ok else ["--vp30-generation-failed"]),
        critical=False, results=results,
    )

    # ── Step 16c: LLM end-of-day report (2026-07-29) ─────────────────────
    # DeepSeek-powered, ARCHIVE_CONTEXT_ONLY. Reads sigma + ledger + council
    # + trainer-intent + mission control. Skips cleanly (exit 0) when
    # DEEPSEEK_API_KEY is not set in .env; non-critical either way.
    run(
        "Step 16c: LLM End-of-Day Report",
        [PY, "scripts/ops/run_llm_intel_brief.py", "--date", date, "--mode", "eod"],
        critical=False, results=results,
    )

    # ── Step 16d: Mission Control FINAL refresh (2026-07-29) ─────────────
    # Step 15 runs before the council (16b), so its MC write carries
    # YESTERDAY'S council verdict — on 2026-07-29 this made Step 20's gate
    # pre-flight read a stale BLOCKED while tonight's council said
    # PASS_TO_LEARNING. ONE_TRUTH's DAY COMPLETE definition requires a
    # final Council + Mission Control refresh; this is it.
    post_council_ok = run(
        "Step 16d: Mission Control final refresh (post-council)",
        [PY, "scripts/ops/update_mission_control.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 17: paper execution bridge close (SIM only) ──────────────────
    run(
        "Step 17: Execution bridge shadow (paper close)",
        [PY, "scripts/ops/run_execution_bridge_shadow.py", "--date", date, "--mode", "SIM", "--audit-results"],
        critical=False, results=results,
    )

    # ── Step 18: verdict-result dedup for router dataset ──────────────────
    run(
        "Step 18: Build innovation protocol",
        [PY, "scripts/ops/build_innovation_protocol.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 19: router lane evidence accumulation ─────────────────────────
    run(
        "Step 19: Router shadow audit",
        [PY, "scripts/ops/router_shadow_audit.py", "--prev-csv", "data/router_shadow_audit_latest.csv"],
        critical=False, results=results,
    )

    # Do not reuse a stale same-date handoff if the current subprocess failed.
    learning_label = "Step 20: Nightly EOD learning runner"
    nightly_ok = False
    if council_ok and post_council_ok:
        nightly_ok = run(
            learning_label,
            [PY, "scripts/ops/nightly_eod_learning_runner.py", "--date", date],
            critical=False, results=results,
        )
    else:
        results.append({"step": learning_label, "ok": False, "critical": False,
                        "reason": "CURRENT_COUNCIL_OR_POST_COUNCIL_REFRESH_FAILED"})

    # ── Step 20B: VCP-03 coherence burn-in log ─────────────────────────────
    # Wired 2026-07-28 — was never in daily pipeline, causing 26 missed days
    # (stuck at 2/10 since 2026-07-01). Script is idempotent: skips if today
    # already logged. Reads velo_heartbeat_latest.json + velo_living_state.json.
    run(
        "Step 20B: VCP-03 coherence burn-in log",
        [PY, "scripts/ops/build_vcp03_burn_in_log.py"],
        critical=False, results=results,
    )

    # ── Steps 20C-20E: canonical learning events ───────────────────────────
    # Wired 2026-08-01. docs/current/ONE_TRUTH.md makes
    # public.canonical_learning_events the operational truth source for
    # learning events and requires the dashboard to read it -- but
    # build_canonical_learning_events.py was never called from any pipeline.
    # The table's only populated date was 2026-07-06 (324 rows from a one-off
    # backfill); Jul 16/24/30/31 all returned 0 while 56 days of local
    # nightly_eod_learning_events_*.jsonl piled up. Identical
    # "generated but never persisted" shape to the Champion scorecard gap
    # fixed 2026-07-16 -- the scorecard half got wired, the learning half
    # never did.
    #
    # 20C/20D re-run the canonical scorecard FIRST because the morning
    # persist writes it pre-race: every row is result-less, so win=False and
    # learning_class=MODEL_MISS across the board. Re-running here, after
    # results are in, is what turns it into real learning input (2026-07-31:
    # 206 wins, MODEL_HIT 33, MODEL_HIT_POLICY_BLOCKED 97). The persist is an
    # idempotent upsert, so this updates the morning's rows in place.
    canonical_csv = ROOT / "data" / "reports" / f"canonical_model_scorecard_{date_tag}.csv"
    scorecard_built = run(
        "Step 20C: Canonical scorecard rebuild (results-aware)",
        [PY, "scripts/ops/build_canonical_model_scorecard.py", "--date", date],
        critical=False, results=results,
    )
    scorecard_persisted = scorecard_built and run(
        "Step 20D: Canonical scorecard persist (post-results)",
        [PY, "scripts/ops/persist_canonical_model_scorecard.py",
         "--date", date, "--csv", str(canonical_csv), "--execute"],
        critical=False, results=results,
    )
    canonical_label = "Step 20E: Canonical learning events build + persist"
    if scorecard_persisted:
        run(
            canonical_label,
            [PY, "scripts/ops/build_canonical_learning_events.py", "--date", date, "--execute"],
            critical=False, results=results,
        )
    else:
        results.append({"step": canonical_label, "ok": False, "critical": False,
                        "reason": "CURRENT_CANONICAL_SCORECARD_NOT_PERSISTED"})

    # ── Step 20F: nightly learning events -> velo_learning_events ──────────
    # Wired 2026-09-13. The runner's own events (Step 20's jsonl) reached
    # Supabase for the last time on 2026-05-22; 59 dates existed only on the
    # laptop until the operator-approved backfill. Idempotent (consumption_id).
    nightly_label = "Step 20F: Persist nightly learning events (velo_learning_events)"
    if nightly_ok:
        run(
            nightly_label,
            [
                PY, "scripts/ops/persist_nightly_learning_events.py",
                "--date", date, "--execute", "--require-runner-handoff",
            ],
            critical=False, results=results,
        )
    else:
        results.append({"step": nightly_label, "ok": False, "critical": False,
                        "reason": "CURRENT_NIGHTLY_LEARNING_HANDOFF_FAILED"})

    # ── Step 21: Passport bank refresh (PHASE A, wired 2026-08-02) ─────────
    # THE BUG THIS CLOSES
    # -------------------
    # data/new_build/passports/horse_passports_v1.jsonl is the ONLY deep
    # horse-career source VELO has. Every Supabase alternative is either in the
    # dead Racing API id space (horse_profiles, racing_horses, horse_bible,
    # horse_mark_profile -- all frozen at/before the 2026-05-14 decommission and
    # unreachable from an rp_uid) or too shallow to be a career at all
    # (racing_horse_runs' rp_uid era began 2026-05-01, so it holds 1-3 runs per
    # horse; measured 2026-08-02, 72 of 79 shared horses were SHALLOWER than the
    # bank). Deriving career_runs/win_rate from it would publish
    # "career_runs=1, win_rate=0.0" for a horse with 17 runs.
    #
    # Every one of these five scripts already existed and worked. None of them
    # was called by ANY orchestrator -- verified by AST enumeration of both
    # run_full_raceday.py and this file. The bank, the queue and
    # form_history_latest.json all carried the identical timestamp
    # 2026-07-29 12:54: the fingerprint of a hand-run that simply stopped.
    # Consequence on 2026-08-02: 116/256 runners had a passport (45.3%), 79 of
    # the 140 missing held an official rating, and Teed Up -- which ran on
    # 2026-07-31 -- was scored MISSING_PASSPORT.
    #
    # WHAT THIS ACTUALLY DRAINS, AND HOW FAST (measured 2026-08-02)
    # -------------------------------------------------------------
    # The queue holds 4,452 horses with status QUEUED_FOR_CAPTURE, every one of
    # them priority 10 (source: upcoming_racecard). All 140 of the horses that
    # were missing a passport on 2026-08-02 are in it -- none is unreachable.
    # But within a priority the tiebreak is ALPHABETICAL BY NAME, not by race
    # date, so the backlog drains A-to-Z rather than most-recently-needed first:
    #
    #     after   500 scraped (1 night):  31 of today's 140 missing filled
    #     after 1,000 scraped (2 nights): 46
    #     after 2,000 scraped (4 nights): 74
    #     after 4,452 scraped (8 nights): 140  (backlog cleared)
    #
    # So coverage climbs steadily rather than jumping. Raise
    # --passport-batch-limit to shorten that; 500 is the queue builder's own
    # default and costs ~12 min at 1.5s/URL. Once the backlog is cleared, a
    # night's new runners are a few hundred at most and 500 keeps pace.
    #
    # WHY IT RUNS HERE, POST-RACING
    # -----------------------------
    # It must never sit in the morning path: it is a ~500-URL scrape and the
    # morning path is racing the clock against RP dropping finished courses from
    # its index once they have run.
    #
    # Every sub-step is critical=False. A failed scrape degrades tomorrow's
    # coverage; it must never fail the night's learning, which has already
    # completed by this point (Steps 20-20E above).
    if args.skip_passport_refresh:
        print(f"\n{'='*70}\n[SKIP] Step 21: Passport bank refresh (--skip-passport-refresh)\n{'='*70}")
    else:
        passport_label = f"passport-bank-{date}"
        queue_path = ROOT / "data" / "racing_post_url_lists" / "passport_bank_next_batch_latest.txt"

        run(
            "Step 21A: Build passport bank scrape queue (+ refresh today's racers)",
            [PY, "scripts/ops/build_rp_passport_bank_queue.py",
             "--batch-limit", str(args.passport_batch_limit),
             "--refresh-todays-runners", date,
             "--execute"],
            critical=False, results=results,
        )

        queue_urls = []
        if queue_path.exists():
            queue_urls = [ln.strip() for ln in queue_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        print(f"\n  Passport queue: {len(queue_urls)} URL(s) at {queue_path.name}")

        if not queue_urls:
            print("  [SKIP] Steps 21B-21E — queue is empty, nothing to capture.")
        elif not (rp_session_healthy() or rp_session_autoheal()):
            # Not a failure: the bank simply does not refresh tonight. Said out
            # loud so it cannot rot silently the way the whole loop just did.
            print(
                "  [SKIP] Steps 21B-21E — RP browser session is not logged in.\n"
                "         The passport bank will NOT refresh tonight and coverage will\n"
                "         decay another day. Fix with:\n"
                f"           python scripts/ops/racing_post_account_collector.py init-login "
                f"--profile-dir {FIREFOX_PROFILE} --execute --wait-seconds 90"
            )
            results.append({"step": "Step 21B-21E: Passport bank refresh (SKIPPED — RP session dead)",
                            "cmd": [], "returncode": 0, "ok": True, "critical": False})
        else:
            # Steps 21B-21D collect horse form from Racing Post's JSON API
            # rather than by scraping the profile page. RP moved horse profiles
            # to Next.js during the 2026-08-05..08-31 outage; the HTML now
            # carries horseProfile.form.data = null and fetches form
            # client-side, so the old scrape read 500 pages, parsed 0, and
            # reported success every night from 2026-09-01. The bank last grew
            # on 2026-08-04.
            #
            # The API 406s unless the request comes from the horse's own
            # profile page, so the collector navigates per horse — roughly the
            # same wall-clock cost as the scrape it replaces.
            print(f"  [OK] Session logged in. Capturing {len(queue_urls)} horse profiles "
                  f"via JSON API (~{len(queue_urls) * 2.0 / 60:.0f} min).")
            captured = run(
                "Step 21B: Capture horse form (RP JSON API)",
                [PY, "scripts/ops/capture_rp_horse_form_api.py",
                 "--date", passport_label, "--url-list", str(queue_path),
                 "--profile-dir", str(FIREFOX_PROFILE),
                 "--delay-seconds", "1.2", "--execute"],
                critical=False, results=results,
            )
            if captured:
                run(
                    "Step 21C: Parse RP form history (API)",
                    [PY, "scripts/ops/parse_rp_form_history_api.py",
                     "--date", passport_label],
                    critical=False, results=results,
                )
                # Default mode is merge-in-place: horses that cannot be rebuilt
                # from this batch are carried over untouched, never dropped. Do
                # NOT pass --rebuild here -- that drops every carry-over row and
                # would shrink the bank to just tonight's scrape.
                run(
                    "Step 21E: Rebuild horse passport bank (merge-in-place)",
                    [PY, "scripts/ops/new_build_horse_passports.py"],
                    critical=False, results=results,
                )
            else:
                print("  [SKIP] Steps 21C-21E — capture failed, nothing new to parse.")

    # ── Step 22: persist local-only artifacts to Supabase ──────────────────
    # Wired 2026-09-13. Council runs, Mission Control, the multi-model ledger,
    # passport bank and dashboard report files had no Supabase home. When the
    # passport refresh was explicitly skipped (the normal ephemeral-cloud path),
    # do not re-upload the tracked historical bank; only persist date-scoped EOD
    # products. A real refresh still persists passports after 21E.
    run(
        "Step 22: Persist daily artifacts (council, MC, ledger, reports)",
        _daily_artifact_persist_command(date, include_passports=not args.skip_passport_refresh),
        critical=False, results=results,
    )

    # ── Summary ────────────────────────────────────────────────────────────
    print(f"\n{'='*70}\nRUN_FULL_RACEDAY_EOD SUMMARY — {date}\n{'='*70}")
    n_ok = sum(1 for r in results if r["ok"])
    n_fail = sum(1 for r in results if not r["ok"])
    for r in results:
        status = "PASS" if r["ok"] else ("FAIL(critical)" if r["critical"] else "FAIL(non-critical)")
        print(f"  [{status:>18}] {r['step']}")
    print(f"\n  {n_ok} passed, {n_fail} failed out of {len(results)} steps.")

    report_path = ROOT / "data" / "reports" / f"run_full_raceday_eod_{date_tag}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps({"date": date, "generated_at": _utc_now(), "results": results}, indent=2), encoding="utf-8")
    print(f"  Report: {report_path}")

    # ── Integrity check: alert via Telegram on any missing critical artefact ──
    import subprocess as _sp
    _ic = _sp.run(
        [PY, "scripts/ops/velo_integrity_check.py", "--date", date, "--mode", "eod"],
        capture_output=False,
    )
    if _ic.returncode != 0:
        print("  [INTEGRITY FAIL] An EOD artefact is missing or the learning chain did not pass "
              "(gate / runner verdict) — Telegram alert sent, exit code 1.")

    # Learning is critical (operator, 2026-12-22): the learning steps stay non-critical so the
    # run still reaches the Step 22 persist, but a night where the learning chain did not pass
    # is a FAILED night. Exit 1 makes velo_daily.sh record it and escalate on consecutive nights;
    # before this, 8 nights of blocked learning all exited 0.
    return eod_exit_code(results, _ic.returncode)


if __name__ == "__main__":
    sys.exit(main())
