#!/usr/bin/env python3
"""
run_full_raceday.py — THE ONE COMMAND

Runs THE_ONE_TRUTH.md Steps 1-9.6 in sequence: live RP racecard capture,
parse/validate, RPDC, live scoring, then every Steps 9.1-9.6 paper
intelligence overlay, New Build, and Champion Intent Shadow. This is the
standing daily contract, codified into one script instead of an operator
(or Claude) manually invoking 15 separate commands and often skipping most
of them -- which is why New Build/Champion Intent/RPDC sat empty on
2026-07-08 despite Old VELO scoring cleanly.

Run this FIRST THING in the morning, before racing starts. RP's live
racecards index drops a course from the listing once its whole card has
finished (confirmed 2026-07-08: Catterick/Yarmouth vanished from the index
by mid-afternoon), so running this late in the day permanently loses
New Build/Champion Intent/RPDC coverage for any course that's already
finished -- there is no way to recover it after the fact.

Idempotent on Step 9: if today's velo_verdicts already exist in Supabase,
scoring is skipped (never overwrites/rescoring a live day) and only the
paper-intelligence/New Build/Champion Intent layers are (re)built.

Usage:
    PYTHONPATH=. venv/bin/python scripts/ops/run_full_raceday.py --date 2026-07-08 --execute
    PYTHONPATH=. venv/bin/python scripts/ops/run_full_raceday.py --date 2026-07-08 --execute --skip-capture

USE venv/bin/python, NOT bare `python` (corrected 2026-08-02). Steps are spawned
with sys.executable, so the launching interpreter is the one the capture steps
get. The venv's Playwright bundles firefox-1532, which owns the RP browser
profile; the system python's bundles firefox-1522, which refuses that profile
("last used with a newer version of this application"). The session probe
surfaces that as a plain FAIL, so a wrong-interpreter launch is indistinguishable
from a logged-out session.
        (use --skip-capture if a racecard/injection already exists for the date
        and only the downstream chain needs to run)

No Telegram send from this script itself (each sub-step uses --no-notify
where it exists). No live staking. No model training. No promotion.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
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
from app.core.runtime_env import load_optional_env_file
from scripts.ops.bounded_subprocess import StepTimeout, run_bounded, timeout_from_env


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


# Every step is bounded here, where it is known which steps the day depends on. A step that
# stalls is stopped (with everything it started) and recorded as failed: a non-critical one costs
# only itself and the day continues; a critical one stops the day with its name on it. Until
# 2026-11-15 nothing here had a limit and the only bound was one 15-minute limit on this whole
# script in rp_cloud_raceday.py, which killed the 2026-11-14 run just before the scorecard persist.
DEFAULT_STEP_TIMEOUT_SECONDS = 900
PASSPORT_CAPTURE_TIMEOUT_SECONDS = 1500  # 400 horses at 1.2s plus the request time: 12 min observed
SCORING_TIMEOUT_SECONDS = 1800


def _probe_lane_status(path: Path, not_before: float) -> tuple[str | None, str | None]:
    """Read a shadow lane's own status artifact, if this step wrote it.

    Fail-soft lanes (exit 0 by contract) report their real outcome in a dated JSON
    file.  A status older than this step's start is a previous attempt and is
    ignored: the wrapper must not report a stale lane as today's result.
    Returns (status, detail); (None, None) when the artifact is absent/stale/unreadable.
    """
    try:
        if not path.exists() or path.stat().st_mtime < not_before - 2:
            return None, None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None, None
        status = data.get("status")
        return (str(status) if status is not None else None), str(data.get("detail") or "")
    except Exception:
        return None, None


def run(
    label: str,
    cmd: list[str],
    *,
    critical: bool,
    results: list[dict],
    timeout: float | None = None,
    status_probe: Path | None = None,
) -> bool:
    print(f"\n{'='*70}\n{label}\n{'='*70}")
    print("  $ " + " ".join(cmd), flush=True)
    limit = timeout or timeout_from_env("VELO_STEP_TIMEOUT_SECONDS", DEFAULT_STEP_TIMEOUT_SECONDS)
    timed_out = False
    step_started = time.time()
    try:
        returncode: int | None = run_bounded(
            label, cmd, cwd=ROOT, env={"PYTHONPATH": "."} | os.environ.copy(), timeout=limit
        )
    except StepTimeout as exc:
        returncode, timed_out = None, True
        print(f"  [TIMEOUT] {exc}")
    ok = returncode == 0
    lane_status: str | None = None
    lane_detail: str | None = None
    if status_probe is not None and not timed_out:
        lane_status, lane_detail = _probe_lane_status(status_probe, step_started)
        if lane_status is not None and lane_status.upper() not in {"OK", "PASS"}:
            ok = False
            print(
                f"  [LANE STATUS {lane_status}] {label} exited {returncode} but its lane "
                f"reports {lane_status}{': ' + lane_detail[:200] if lane_detail else ''}"
            )
    results.append(
        {
            "step": label, "cmd": cmd, "returncode": returncode, "ok": ok,
            "critical": critical, "timed_out": timed_out, "lane_status": lane_status,
        }
    )
    if not ok:
        outcome = "timed out" if timed_out else (
            f"exited {returncode}" if lane_status is None else f"lane status {lane_status}"
        )
        print(f"  [{'CRITICAL FAIL' if critical else 'NON-CRITICAL FAIL'}] {label} {outcome}")
        if critical:
            print("\nSTOPPING — critical step failed. Fix and rerun (safe to resume with --skip-capture if capture already succeeded).")
    return ok


class IdempotenceCheckError(RuntimeError):
    """The already-scored check could not be completed and must block the run."""


def ensure_local_verdict_archive(date: str, results: list[dict]) -> bool:
    """Restore the dated verdict JSON when a clean cloud worker skipped scoring.

    The completed Supabase pipeline run is the idempotence authority, while the
    dated JSON is the input contract for downstream shadow jobs.  Hydration is
    read-only with respect to canonical state and must fail closed if it cannot
    materialize the downstream input.
    """
    local_archive = ROOT / "data" / f"velo_prime_verdicts_{date.replace('-', '_')}.json"
    if local_archive.exists():
        return True
    if not run(
        "Step 9 restore: hydrate local verdict archive from Supabase",
        [PY, "scripts/ops/sync_verdicts_from_supabase.py", "--date", date],
        critical=True,
        results=results,
    ):
        return False
    if local_archive.exists():
        return True
    print(
        "\n[CRITICAL] Supabase reports a completed scoring run, but read-only "
        f"hydration did not create {local_archive}."
    )
    return False


def ensure_durable_runner_snapshot(date: str, results: list[dict]) -> bool:
    """Verify canonical runner rows and materialize their latest local JSONL.

    This intentionally runs even when a local snapshot exists.  A local file
    proves only that the current ephemeral container wrote to disk; it does not
    prove the batch can be recovered by tomorrow's clean container.
    """
    hydrated = run(
        "Step 9 durable runner snapshots: verify and hydrate from Supabase",
        [PY, "scripts/ops/sync_runner_snapshots_from_supabase.py", "--date", date],
        critical=False,
        results=results,
    )
    if not hydrated:
        if not run(
            "Step 9 recovery: persist runner snapshots from frozen verdicts",
            [PY, "scripts/ops/recover_runner_snapshots_from_verdicts.py", "--date", date],
            critical=True,
            results=results,
        ):
            return False
        if not run(
            "Step 9 recovery proof: hydrate recovered runner snapshots",
            [PY, "scripts/ops/sync_runner_snapshots_from_supabase.py", "--date", date],
            critical=True,
            results=results,
        ):
            return False
    pattern = f"runner_snapshots_{date.replace('-', '_')}_*.jsonl"
    if any((ROOT / "data").glob(pattern)):
        return True
    print(
        "\n[CRITICAL] Durable runner snapshot hydration returned success but did "
        f"not materialize data/{pattern}."
    )
    return False


def verdicts_already_persisted(date: str) -> bool:
    """True if a completed, PASS-status "velo-prime-scoring" pipeline_runs row already
    exists for this date -- i.e. today has already been scored and must not be rescored.

    Queries pipeline_runs (source_date/run_state/status), not velo_verdicts.race_id --
    real RP race_ids are plain numeric (e.g. 924613) and do not encode the date, so the
    previous `race_id LIKE '%YYYYMMDD%'` check almost never matched real data (confirmed
    mechanism behind the 2026-07-15 double-scoring overwrite; salvaged 2026-07-29 from
    fix/canonical-daily-run-p0-gaps bb35c69). pipeline_runs is the same table
    run_prime_today.py's own _open_pipeline_run()/_close_pipeline_run() already write to
    for this exact service_name, so this reuses existing, proven state.

    Raises IdempotenceCheckError instead of returning a guess when the check cannot be
    completed. A broken idempotence check must block the run, not silently permit a
    second scoring pass for a date that may already be scored.
    """
    load_optional_env_file(ROOT / ".env")
    import os
    from supabase import create_client

    try:
        sb = create_client(
            os.environ["SUPABASE_URL"],
            os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY"),
        )
    except Exception as e:
        raise IdempotenceCheckError(
            f"Could not connect to Supabase to check prior scoring state for {date}: {e}"
        ) from e

    try:
        r = (
            sb.table("pipeline_runs")
            .select("id", count="exact")
            .eq("service_name", "velo-prime-scoring")
            .eq("source_date", date)
            .eq("run_state", "completed")
            .eq("status", "PASS")
            .execute()
        )
    except Exception as e:
        raise IdempotenceCheckError(
            f"Could not query pipeline_runs to check prior scoring state for {date}: {e}"
        ) from e

    return (r.count or 0) > 0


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
    # Step 0 is FormFav readiness. Load the existing runtime environment before
    # that first subprocess so cache credentials are inherited from the start.
    load_optional_env_file(ROOT / ".env")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--execute", action="store_true", required=True, help="Required — this runs real captures and scoring.")
    parser.add_argument("--skip-capture", action="store_true", help="Skip Steps 1-3 (assumes racecard_injection.json already exists for --date)")
    parser.add_argument(
        "--authorised-rescore-reason",
        default=None,
        help="Explicit incident/reason for an append-only governed rescore of an already-PASS date.",
    )
    parser.add_argument("--skip-passport-topup", action="store_true",
                        help="Skip the pre-scoring passport top-up for today's runners.")
    parser.add_argument("--passport-topup-limit", type=int, default=400,
                        help="Max horses to capture in the top-up (default 400, ~8 min).")
    parser.add_argument(
        "--allow-partial-formfav",
        action="store_true",
        help="Steps 0 and 5.6 normally STOP the run unless FormFav is ready and enriches 100%% of GB/IE races. "
             "This lets the run continue to scoring even if FormFav is partial or down (use only on purpose).",
    )
    parser.add_argument(
        "--allow-missing-pdfs",
        action="store_true",
        help="Bypass the PDF-ingestion half of the scoring readiness gate (passport check is never overridable).",
    )
    args = parser.parse_args()

    date = args.date
    results: list[dict] = []

    print(f"RUN_FULL_RACEDAY — {date} — started {_utc_now()}")

    # ── Step 0: FormFav first ────────────────────────────────────────────
    # FormFav is continuous and cloud-side; the RP capture is perishable and
    # local. Confirm FormFav's stored data for the day is complete and fresh
    # BEFORE spending the RP capture, so the info is already there when RP lands.
    if not run(
        "Step 0: FormFav readiness (stored before RP capture)",
        [PY, "scripts/ops/formfav_readiness.py", "--date", date, "--countries", "gb,ie"],
        critical=not args.allow_partial_formfav, results=results,
    ) and not args.allow_partial_formfav:
        return 1

    # ── Durable state: Supabase -> disk (2026-11-15) ─────────────────────
    # The passport bank and the per-run form history were kept on the laptop. A cloud container
    # starts from the git copies (2026-08-04), so New Build scored with a quarter of its
    # passports and Champion Intent with a tenth of its history. Supabase is the store now.
    # Non-critical: if it cannot be reached the day runs on the git copies and says so.
    run("Durable state: hydrate passport bank and form history from Supabase",
        [PY, "scripts/ops/cloud_state.py", "--hydrate"], critical=False, results=results)

    # ── Pre-flight: RP session health ────────────────────────────────────
    if not args.skip_capture:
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

    # ── Steps 1-3: live racecard capture ─────────────────────────────────
    if not args.skip_capture:
        if not run(
            "Step 1: Capture racecard index (headless — gets ALL UK venues)",
            [PY, "scripts/ops/capture_index_headless.py", "--date", date],
            critical=True, results=results,
        ):
            return 1

        if not run(
            "Step 2: Build racecard URL list",
            [PY, "scripts/ops/build_racing_post_racecard_url_list.py",
             "--date", date, "--target-date", date, "--execute"],
            critical=True, results=results,
        ):
            return 1

        url_list = ROOT / "data" / "racing_post_url_lists" / f"rp_racecards_{date}.txt"
        n_urls = len([l for l in url_list.read_text().splitlines() if l.strip()]) if url_list.exists() else 0
        print(f"\n  {n_urls} racecard URLs to capture.")
        if n_urls == 0:
            print("  [WARN] 0 URLs found — either no UK/IRE racing today or the index capture was empty. Stopping.")
            return 1

        if not run(
            "Step 3: Capture individual racecard pages",
            [PY, "scripts/ops/racing_post_account_collector.py", "capture",
             "--date", date, "--url-list", str(url_list), "--profile-dir", str(FIREFOX_PROFILE),
             "--delay-seconds", "1.5", "--execute", "--batch-size", "0"],
            critical=True, results=results,
        ):
            return 1

        # ── Step 3.5: supplementary capture of the "_intl" URL list ──────
        # build_racing_post_racecard_url_list.py classifies each venue slug
        # into UK/IRE vs international via a hand-maintained allowlist
        # (UK_IRE_VENUES). That allowlist has twice been caught missing a
        # genuine UK/IRE course (Dundalk-AW on 2026-07-12, Newton Abbot on
        # 2026-07-13), silently dropping the entire course from the day's
        # card until an operator noticed and manually recovered it.
        #
        # The permanent fix is architectural, not just patching the
        # allowlist: capture every race RP shows for the date regardless
        # of that classification, and let the real per-race jurisdiction
        # data (parsed from each race's own RP page payload, resolved by
        # normalize_race()/_resolve_jurisdiction() in
        # workers/racing_api_normalizer.py at Step 2b of
        # run_prime_today.py) decide inclusion. That check is independent
        # of the venue-name allowlist and already correctly excludes
        # genuinely non-UK/IRE cards (e.g. Deauville, Sha Tin) using each
        # race's actual country field, so capturing the intl list here
        # costs a handful of extra page fetches for races that get
        # correctly filtered out downstream, in exchange for never again
        # silently losing a genuine UK/IRE course to an incomplete list.
        intl_url_list = ROOT / "data" / "racing_post_url_lists" / f"rp_racecards_{date}_intl.txt"
        n_intl_urls = (
            len([l for l in intl_url_list.read_text().splitlines() if l.strip()])
            if intl_url_list.exists() else 0
        )
        if n_intl_urls:
            print(f"\n  {n_intl_urls} supplementary (intl-classified) racecard URLs to capture.")
            run(
                "Step 3.5: Capture supplementary intl-classified racecard pages",
                [PY, "scripts/ops/racing_post_account_collector.py", "capture",
                 "--date", date, "--url-list", str(intl_url_list), "--profile-dir", str(FIREFOX_PROFILE),
                 "--delay-seconds", "1.5", "--execute", "--batch-size", "0"],
                critical=False, results=results,
            )
        else:
            print("\n  0 supplementary intl-classified racecard URLs — nothing to capture.")

    # ── Step 4-5: parse + validate ───────────────────────────────────────
    if not run(
        "Step 4: Parse racecard captures",
        [PY, "scripts/ops/parse_racing_post_racecard_capture.py",
         "--date", date, "--capture-label", date, "--write-standard-cache", "--execute"],
        critical=True, results=results,
    ):
        return 1

    injection_path = ROOT / "data" / "racing_post_account_parsed" / date / "racecard_injection.json"
    if not run(
        "Step 5: Validate injection",
        [PY, "scripts/ops/validate_rp_injection.py", "--injection-path", str(injection_path)],
        critical=True, results=results,
    ):
        return 1

    # ── Step 5.1: Backfill Supabase races metadata table ──────────────────
    # `races` (course/time/race_name) was only ever written by the old
    # Racing API ingestion worker, decommissioned 2026-05-14. Nothing
    # replaced it for the RP pipeline, so the table silently stopped
    # getting new rows on 2026-05-06 -- every dashboard publish since then
    # joined verdicts to `races` by race_id and got nothing back, showing
    # blank course/time/race_name for every runner, every day, undetected
    # until 2026-07-26. This step closes that gap permanently.
    run(
        "Step 5.1: Backfill races metadata table",
        [PY, "scripts/ops/backfill_races_table.py", "--date", date, "--execute"],
        critical=False, results=results,
    )

    # ── Step 5.5: Build racecard_merged from injection ───────────────────
    # Required before Step 9 -- run_prime_today.py --source rp reads
    # data/racecard_merged/racecard_*_{date}.json. This step was missing
    # from the chain, which caused Step 9 to fail with "no RP merged files
    # found" on every unattended run (root-caused 2026-07-10 -- Step 9 ran
    # at 09:26 UTC and crashed; the merged files weren't written until
    # 09:27-09:28 by a manual rerun of this exact command).
    if not run(
        "Step 5.5: Build racecard_merged from injection",
        [PY, "scripts/ops/build_racecard_merged_from_injection.py",
         "--date", date, "--injection-path", str(injection_path)],
        critical=True, results=results,
    ):
        return 1

    # ── Step 5.55: Horse Arrival Snapshot packets ────────────────────────
    # Reads the racecard_merged files built in Step 5.5 and processes each
    # runner's RP Spotlight comment through the factual-evidence parser
    # (rich_context_comment_intelligence). Results go to Supabase
    # rp_arrival_snapshot_facts (append-only) and a local ledger file.
    # Non-critical: a failure here thins snapshot coverage but does not block
    # scoring. Prime probabilities are NEVER read from this table.
    run(
        "Step 5.55: Horse Arrival Snapshot packets",
        [PY, "scripts/ops/build_arrival_snapshot_packets.py", "--date", date],
        critical=False, results=results,
    )

    # ── Step 5.6: FormFav UK enhanced shadow feature card ────────────────
    # Uses the SAME RP merged racecards that Step 9 will score. This is
    # deliberately shadow-only: it builds pace/form/class/track-bias features
    # and persists an audit artifact but cannot alter Prime probabilities.
    # run() only reports; it never raised. Until 2026-10-15 this call's result
    # was ignored, so a failed enrichment (0/40 races, "FORMFAV_API_KEY is not
    # configured") still went on to score. The result now decides.
    if not run(
        "Step 5.6: FormFav UK enhanced shadow features",
        [PY, "scripts/ops/run_formfav_uk_enhanced_shadow.py",
         "--date", date, "--countries", "gb,ie", "--persist-artifact"]
        + (["--min-coverage", "0"] if args.allow_partial_formfav else []),
        critical=not args.allow_partial_formfav, results=results,
    ) and not args.allow_partial_formfav:
        print("\n[BLOCKED] FormFav enrichment did not reach the required coverage; "
              "scoring (Step 9) will not start. Fix FormFav, or rerun with --allow-partial-formfav "
              "to score without it (loudly, on purpose).")
        return 1

    # ── Step 6: New Build current-card feed ──────────────────────────────
    standard_cache = ROOT / "data" / f"racecards_{date.replace('-', '_')}_standard.json"
    run(
        "Step 6: New Build current-card feed",
        [PY, "scripts/ops/new_build_current_card_feed.py",
         "--racecard-path", str(standard_cache), "--execute"],
        critical=False, results=results,
    )

    # ── Step 8.5: RPDC ────────────────────────────────────────────────────
    run(
        "Step 8.5: RPDC daily",
        [PY, "scripts/ops/build_rpdc_daily.py", "--date", date],
        critical=False, results=results,
    )
    run(
        "Step 8.5b: RPDC tag matched-control scorecard",
        [PY, "scripts/ops/build_rpdc_tag_cumulative_scorecard.py", "--date", date],
        critical=False, results=results,
    )
    run(
        "Step 8.5c: Horse journey matched-control scorecard",
        [PY, "scripts/ops/build_horse_journey_cumulative_scorecard.py", "--date", date],
        critical=False, results=results,
    )

    # ── Auto-ingest RP ratings-sheet PDFs from the inbox (2026-07-30) ─────
    # The 07:00 run self-blocked at the readiness gate every single automated
    # morning (2026-07-24/25/30) purely because the six sheets per venue were
    # copied and ingested by hand. This discovers them by venue+date from the
    # operator's inbox folder and ingests them. Non-critical by design: if the
    # sheets are not downloaded yet, the gate below still blocks — this step
    # only removes the manual copy/ingest work, it does not weaken the gate.
    # ── Passport top-up for today's runners (wired 2026-09-04) ───────────
    # THE COVERAGE PROBLEM THIS FIXES
    #
    # 11 of the New Build champion's 45 features are pp_*, sourced from the
    # passport bank. The bank is refreshed in the EVENING (EOD Step 21), and
    # its queue drained alphabetically inside a single priority tier -- so a
    # horse declared for this afternoon waited behind every name earlier in
    # the alphabet. Measured this morning before the fix: 248 of 469 runners
    # had a passport, 47.3%. Half the field was scored with pp_* null while
    # every New Build model was trained on rows where those fields existed.
    # That training/serving skew is the most likely reason Lane C backtests
    # at 28.4% SR and runs at 16.3% on the live ledger.
    #
    # build_rp_passport_bank_queue.py now promotes horses racing within 48h to
    # priority 1, so this top-up captures today's missing runners specifically
    # rather than grinding the general backlog.
    #
    # WHY IT IS SAFE IN THE MORNING PATH
    # The perishable step is the racecard capture above -- RP drops a course
    # from its index once it has run. This step comes after that, reads the
    # merged cards, and costs ~1.2s per horse over the JSON API (a few hundred
    # horses, so minutes not tens of minutes). Every sub-step is non-critical:
    # a failure here thins pp_* coverage for today and nothing else.
    if not args.skip_passport_topup:
        run("Passport top-up: queue today's runners first",
            [PY, "scripts/ops/build_rp_passport_bank_queue.py",
             "--batch-limit", str(args.passport_topup_limit), "--execute"],
            critical=False, results=results)

        _queue = ROOT / "data" / "racing_post_url_lists" / "passport_bank_next_batch_latest.txt"
        _urls = [ln for ln in _queue.read_text(encoding="utf-8").splitlines() if ln.strip()] if _queue.exists() else []
        if not _urls:
            print("\n[SKIP] Passport top-up — queue empty, every runner already banked.")
        else:
            # Deliberately NOT gated on rp_session_healthy(). The login belongs
            # to the old HTML scrape; the JSON API this step calls serves
            # form/record/profile logged-out. Measured 2026-09-04 with the probe
            # reporting SESSION_LOGGED_OUT: 242/285 horses captured, 53 run
            # fields each, career record present — indistinguishable from the
            # previous day's logged-in capture. A session gate here would have
            # skipped a run that took today's coverage from 52.9% to 91.3%.
            if not rp_session_healthy():
                print("\n  [WARN] RP session logged out — continuing; the form API does "
                      "not require it. Unraced horses will still 404, which is correct.")
            _label = f"passport-topup-{date}"
            print(f"\n  Passport top-up: {len(_urls)} horse(s) (~{len(_urls) * 1.2 / 60:.0f} min at 1.2s)")
            if run("Passport top-up: capture horse form (RP JSON API)",
                   [PY, "scripts/ops/capture_rp_horse_form_api.py",
                    "--date", _label, "--url-list", str(_queue),
                    "--profile-dir", str(FIREFOX_PROFILE),
                    "--delay-seconds", "1.2", "--execute"],
                   critical=False, results=results, timeout=PASSPORT_CAPTURE_TIMEOUT_SECONDS):
                run("Passport top-up: parse RP form history (API)",
                    [PY, "scripts/ops/parse_rp_form_history_api.py", "--date", _label],
                    critical=False, results=results)
                if run("Passport top-up: rebuild passport bank (merge-in-place)",
                       [PY, "scripts/ops/new_build_horse_passports.py"],
                       critical=False, results=results):
                    # Keep what was just captured: without this the container exits and
                    # tomorrow starts from the same stale bank.
                    run("Durable state: persist new form history and passports to Supabase",
                        [PY, "scripts/ops/cloud_state.py", "--persist"],
                        critical=False, results=results)
                    # Step 6 built the feed before the top-up, so today's lanes would not see
                    # the horses just captured (2026-11-12: 59 of 224 runners had a passport
                    # after a top-up that captured 150). Rebuild it from the refreshed bank.
                    run("Step 6b: New Build current-card feed (after passport top-up)",
                        [PY, "scripts/ops/new_build_current_card_feed.py",
                         "--racecard-path", str(standard_cache), "--execute"],
                        critical=False, results=results)

    # Fetch the sheets BEFORE ingesting them (wired 2026-09-04). The ingest
    # step below has always worked; nothing ever downloaded its input, so it
    # spent 2026-08-04 to 09-04 exiting 0 on an empty inbox while
    # postdata_score, plot_conviction and or_run_history all sat at 0%.
    # Race day carries the full F_ sheet set; the day before carries only five
    # of eight overnight O_ sheets (no postdata), which is why this belongs
    # here and not in the evening EOD next to the passport scrape.
    run("Fetch RP meeting PDFs from Newspaper Form tab",
        [PY, "scripts/ops/fetch_rp_meeting_pdfs.py", "--date", date, "--execute"],
        critical=False, results=results)

    run("Auto-ingest RP PDFs from inbox",
        [PY, "scripts/ops/auto_ingest_pdf_inbox.py", "--date", date, "--execute"],
        critical=False, results=results)

    # ── SCORING READINESS GATE — hard law, added 2026-07-18 ──────────────
    # Nothing past this point runs until (1) the New Build passport feed
    # exists for this date and (2) every GB/IRE venue racing today has RP
    # PDF ratings-sheet enrichment merged into its racecard_merged file.
    # Origin: this exact daily failure repeated -- scoring and the full
    # downstream report chain ran before PDFs landed, forcing a manual
    # re-run of 6+ reports every time PDFs arrived late, and repeatedly
    # opened the door to phantom-race/ID-mismatch bugs (2026-07-17 Hamilton
    # incident). --allow-missing-pdfs bypasses check (2) only, for venues
    # that genuinely never get RP PDFs; passport is never overridable.
    from scripts.ops.check_scoring_readiness_gate import (
        check_passport, check_passport_coverage, check_pdf_ingestion, format_coverage_line,
    )

    print(f"\n{'='*70}\nSCORING READINESS GATE\n{'='*70}")
    passport_ok, passport_msg = check_passport(date)
    print(f"  Passport:       {'OK   ' if passport_ok else 'FAIL '} {passport_msg}")
    # PHASE D (2026-08-02) — passport PRESENCE passed every day while real
    # coverage sat at 45-63%, because the feed emits a row per runner whether
    # or not a passport was found. Report the number every day, warn-only.
    _cov_ok, _cov_stats = check_passport_coverage(date)
    for _i, _line in enumerate(format_coverage_line(_cov_stats)):
        print(f"  Passport cover: {_line}" if _i == 0 else f"  {_line}")
    # The coverage line above is a warning in a log. Record the verdict where it travels with
    # the lanes it affects: a file the scorecard build stamps onto New Build / Champion Intent
    # rows, persisted with the day's artifacts. Prime is unaffected and scores either way.
    from scripts.ops import new_build_input_health as _nb_health

    _nb_verdict = _nb_health.assess(date, hydrate=_nb_health.hydrate_outcome(results), coverage=_cov_stats)
    _nb_health.write(_nb_verdict)
    print(f"  New Build inputs: {_nb_verdict['status']}" + "".join(f"\n    - {r}" for r in _nb_verdict["reasons"]))
    # PDF ingestion is a WARNING, not a blocker (operator ruling 2026-08-02).
    #
    # It blocked whole days that were otherwise complete. On 2026-08-02 live
    # capture succeeded (27 races, 267 runners, all PASS) and the passport feed
    # built fine at 548K, but zero PDFs had been dropped in the inbox, so the
    # gate stopped the day entirely -- no verdicts, no reports, nothing. Same on
    # 07-24, 07-25, 07-30, 07-31.
    #
    # The ordering argument is what settles it. Of the three inputs, only live
    # capture is perishable -- RP drops a course from its index once that course
    # finishes racing. The passport feed is DERIVED from that capture (Step 6
    # reads racecards_{date}_standard.json), so it cannot precede it. PDFs are
    # the one input that is not perishable at all: the same six sheets ingest
    # identically at 07:00 or at midnight. Blocking the perishable-critical path
    # on the one non-perishable input is backwards -- late PDFs are recoverable
    # by re-ingesting and re-running the merge; a missed capture never is.
    #
    # Per this file's own model/data-source table, PDF sheets are "optional,
    # additive context only" for Old VELO and No-RPR, and New Build / Champion
    # Intent / RPDC need the live capture rather than the sheets. So a PDF-less
    # day still scores every model; it loses postdata_score and
    # or_compression_score, which thins the High-Conviction PDF panel and Deep
    # Race Agent.
    #
    # The passport check below stays HARD and non-overridable: it is what stops
    # New Build, Champion Intent and RPDC scoring against an empty passport bank
    # and silently emitting garbage lanes.
    if args.allow_missing_pdfs:
        pdf_ok, ok_venues, missing_venues = True, [], []
        print("  PDF ingestion:  SKIP  --allow-missing-pdfs set")
    else:
        pdf_ok, ok_venues, missing_venues = check_pdf_ingestion(date)
        print(f"  PDF ingestion:  {'OK   ' if pdf_ok else 'WARN '} ingested={ok_venues or []} missing={missing_venues or []}")
        if not pdf_ok:
            print(
                "  [WARN] Scoring proceeds without PDF enrichment for the venues above.\n"
                "         Old VELO/No-RPR lose postdata_score + or_compression_score;\n"
                "         New Build / Champion Intent / RPDC are unaffected (they need\n"
                "         live capture, not sheets). Drop the sheets in and re-run\n"
                "         auto_ingest_pdf_inbox.py + the merge to enrich this date later."
            )
    if not passport_ok:
        print(
            "\n[BLOCKED] Passport feed missing or empty — no scoring, no downstream reports.\n"
            "  This check is not overridable: New Build, Champion Intent and RPDC would\n"
            "  otherwise score against an empty passport bank and emit silent garbage."
        )
        return 1

    # ── Step 9: live scoring (idempotent — never overwrite an already-scored day) ──
    try:
        already_scored = verdicts_already_persisted(date)
    except IdempotenceCheckError as e:
        print(f"\n[CRITICAL] Idempotence check failed — refusing to risk a double scoring pass: {e}")
        return 1
    if already_scored and not args.authorised_rescore_reason:
        print(f"\n[SKIP] Step 9: {date} already scored (completed PASS pipeline_runs row) — not re-scoring/overwriting.")
        # Railway cron containers start from a clean image.  A PASS row in
        # Supabase therefore proves scoring completed, but does not imply the
        # dated local verdict JSON exists in this container.  Every downstream
        # shadow consumes that JSON.  Hydrate it read-only before continuing so
        # an idempotent scoring skip cannot turn a successful day into a failed
        # job (observed 2026-11-03).
        if not ensure_local_verdict_archive(date, results):
            return 1
    else:
        rescore_args = (
            ["--authorised-rescore-reason", args.authorised_rescore_reason]
            if args.authorised_rescore_reason
            else []
        )
        if not run(
            "Step 9: Live scoring (run_prime_today.py)",
            [PY, "scripts/ops/run_prime_today.py", "--date", date, "--source", "rp", "--no-notify"]
            + (["--allow-missing-pdfs"] if args.allow_missing_pdfs else [])
            + rescore_args,
            critical=True, results=results, timeout=SCORING_TIMEOUT_SECONDS,
        ):
            return 1

    # A verdict PASS is not sufficient for downstream model completeness.
    # Railway cron containers are ephemeral, and Old VELO consumes the full
    # per-runner JSONL rather than the top-pick verdict archive.  Hydrate the
    # latest batch from canonical storage on every path: this reconstructs the
    # file after an idempotent scoring skip and also proves a fresh scoring run
    # actually persisted its runner rows.  The command is read-only against
    # Supabase and must fail closed when durable rows are absent.
    if not ensure_durable_runner_snapshot(date, results):
        return 1

    # Same ephemeral-container problem for the run-observability packet: when
    # Railway scores the day, the packet exists only in velo_report_artifacts.
    # Mission Control reads source truth from the LOCAL packet and otherwise
    # reports UNKNOWN, which makes the council return EVIDENCE_INCOMPLETE and
    # blocks the nightly learning handoff (every night 2026-12-19..22).
    # Read-only hydration; non-critical because the EOD run retries it.
    run(
        "Step 9 run-observability packet: hydrate from Supabase",
        [PY, "scripts/ops/sync_observability_from_supabase.py", "--date", date],
        critical=False,
        results=results,
    )

    # Evidence-only factual lanes.  This reads immutable packets after the
    # canonical run and writes a date-scoped readiness report; it never scores
    # a FormFav provider prediction or changes Prime.  The report is persisted
    # with the rest of the dashboard artifacts at the end of this command.
    run("Step 9 factual FormFav ablation evidence",
        [PY, "scripts/ops/build_formfav_factual_ablation.py", "--date", date],
        critical=False, results=results)

    # ── Steps 9.1-9.6: paper intelligence overlays ───────────────────────
    # The four core models (Old VELO, New Build, No-RPR/SQPE Shadow, Champion
    # Intent Shadow) are critical=True: they must score every day without
    # fail, together, as one atomic run. A silent failure in any of these is
    # a FAILED day, not a partial pass (hard law, added 2026-07-18).
    if not run("Step 9.1: Radical Shadow (No-RPR)",
        [PY, "scripts/ops/run_radical_shadow_today.py", "--date", date], critical=True, results=results):
        return 1
    # Mid-Price Specialist shadow lane (2026-07-29): paper-only, non-critical —
    # a new lane must never block the day. Feeds mp_* ledger columns via Step 12B.
    run("Step 9.1b: Mid-Price Specialist Shadow",
        [PY, "scripts/ops/run_midprice_shadow_today.py", "--date", date], critical=False, results=results)
    # MDS-heavy blend shadow lane (operator-approved 2026-09-13): re-ranks the same
    # live components sqpe .10 / MDS .90 / improvement 0. Paper-only, non-critical.
    # Must run before the canonical scorecard build below, which reads its packet.
    run("Step 9.1c: MDS-Heavy Blend Shadow",
        [PY, "scripts/ops/run_mds_heavy_shadow_today.py", "--date", date], critical=False, results=results)
    # Horse-history candidate (2026-11-14): leak-free, NOT_PROMOTED, shadow only.
    # Reads Supabase history and writes data/horse_history_shadow/<date>.json.
    # Fail-soft by design: any error writes a FAILED status and the day continues.
    # The lane is fail-soft by contract (exit 0, FAILED status in its dated artifact),
    # so the wrapper probes the status file: an rc of 0 no longer means a green step.
    run("Step 9.1d: Horse-History Candidate Shadow",
        [PY, "scripts/ops/run_horse_history_shadow.py", "--date", date], critical=False, results=results,
        status_probe=ROOT / "data" / "horse_history_shadow" / f"{date}.json")
    run("Step 9.2: Tri-Lane Stress Test",
        [PY, "scripts/ops/run_tri_lane_stress_test.py", "--date", date, "--ruleset", "v2"], critical=False, results=results)
    tri_lane_json = ROOT / "data" / "reports" / f"tri_lane_stress_test_{date.replace('-', '_')}_v2.json"
    run("Step 9.3: Tri-Lane Agent Review",
        [PY, "scripts/ops/build_tri_lane_agent_review.py", "--packet", str(tri_lane_json)], critical=False, results=results)
    pdf_dir = ROOT / "data" / "incoming_pdfs" / date
    run("Step 9.4: Deep Race Agent V1",
        [PY, "scripts/ops/build_deep_race_agent_v1.py", "--date", date, "--downloads", str(pdf_dir)], critical=False, results=results)
    run("Step 9.5: Course Master",
        [PY, "scripts/ops/build_course_master.py", "--date", date], critical=False, results=results)
    if not run("Step 9.6: Old VELO Three-Option Card",
        [PY, "scripts/ops/build_old_velo_three_option_card.py", "--date", date], critical=True, results=results):
        return 1

    # ── New Build two-lane + Champion Intent Shadow ──────────────────────
    if not run("New Build: Two-Lane Score",
        [PY, "scripts/ops/new_build_two_lane_score.py", "--date", date, "--execute"], critical=True, results=results):
        return 1
    run("Champion Intent: Features",
        [PY, "scripts/ops/build_current_card_intent_features.py",
         "--standard-cache", str(standard_cache), "--date", date, "--execute"], critical=False, results=results)
    if not run("Champion Intent: Shadow Scorecard",
        [PY, "scripts/ops/build_intent_shadow_scorecard.py", "--date", date, "--execute"], critical=True, results=results):
        return 1

    # ── New Build Policy V1 (paper scorer + decision policy) ──────────────
    # Was entirely manual before 2026-07-26: paper_scorer.py called
    # model.predict_proba() on a raw lightgbm.basic.Booster (no such method,
    # crashed every time) and never wrote the per-date file
    # new_build_decision_policy_run.py needs, so NEW_BUILD_POLICY_V1 had no
    # input for any date. Both fixed same day; wiring in so it runs with
    # everything else instead of needing a manual run each day.
    run("New Build: Paper Score Today",
        [PY, "scripts/ops/new_build_paper_score_today.py", "--execute",
         "--racecard-path", str(standard_cache)], critical=False, results=results)
    run("New Build: Decision Policy V1",
        [PY, "scripts/ops/new_build_decision_policy_run.py", "--date", date], critical=False, results=results)

    # ── Canonical model scorecard: build + persist (all four models measured
    # every day -- New Build and Champion Intent were previously producing
    # real predictions that were never persisted to the canonical join Sigma
    # reads from, showing as n/a forever. Added 2026-07-16. ──────────────────
    canonical_csv = ROOT / "data" / "reports" / f"canonical_model_scorecard_{date.replace('-', '_')}.csv"
    run("Canonical Model Scorecard: Build",
        [PY, "scripts/ops/build_canonical_model_scorecard.py", "--date", date], critical=False, results=results)
    run("Canonical Model Scorecard: Persist",
        [PY, "scripts/ops/persist_canonical_model_scorecard.py", "--date", date, "--csv", str(canonical_csv), "--execute"],
        critical=False, results=results)

    # ── Sidecar Stack Operator Card ──────────────────────────────────────
    # Added 2026-07-18: this was only ever run via the separate
    # velo_daily_harness.py orchestrator, not run_full_raceday.py, so the
    # dashboard's sidecar_stack_latest.json silently went 11 days stale
    # (last generated 2026-07-07) while every other panel refreshed daily.
    run("Sidecar Stack Operator Card",
        [PY, "scripts/audit/sidecar_stack_operator_card.py", "--date", date], critical=False, results=results)

    # ── LLM morning suggestions brief (2026-07-29) ───────────────────────
    # DeepSeek-powered, ARCHIVE_CONTEXT_ONLY. Skips cleanly (exit 0) when
    # DEEPSEEK_API_KEY is not set in .env; non-critical either way.
    run("LLM Morning Suggestions Brief",
        [PY, "scripts/ops/run_llm_intel_brief.py", "--date", date, "--mode", "suggestions"],
        critical=False, results=results)

    # ── Dashboard daily predictions staging (2026-12-23) ──────────────────
    # publish_daily_predictions_to_dashboard.py was never called by an
    # orchestrator: dashboard_daily_predictions_{date}.json only existed on days
    # someone ran it by hand (last manual run 2026-12-21 11:28 for the 19th and
    # 20th), while velo_integrity_check requires it every morning. Reads
    # Supabase verdicts + the local verdict file and writes one local JSON; no
    # Supabase write, no scoring change. Must run before the artifact persist.
    run("Dashboard daily predictions staging (local JSON)",
        [PY, "scripts/ops/publish_daily_predictions_to_dashboard.py", "--date", date],
        critical=False, results=results)

    # ── Persist the dashboard's report files to Supabase (2026-09-13) ─────
    # Railway serves the dashboard from git + Supabase and cannot see these
    # local files; app/main.py now reads velo_report_artifacts first.
    run("Persist dashboard report artifacts (Supabase)",
        [PY, "scripts/ops/persist_daily_artifacts.py", "--kind", "reports", "--date", date, "--execute"],
        critical=False, results=results)

    # ── Summary ───────────────────────────────────────────────────────────
    print(f"\n{'='*70}\nRUN_FULL_RACEDAY SUMMARY — {date}\n{'='*70}")
    n_ok = sum(1 for r in results if r["ok"])
    n_fail = sum(1 for r in results if not r["ok"])
    for r in results:
        if r["ok"]:
            status = "PASS"
        elif r["critical"]:
            status = "FAIL(critical)"
        else:
            lane = r.get("lane_status")
            status = f"FAIL(non-critical){' [' + lane + ']' if lane else ''}"
        print(f"  [{status:>18}] {r['step']}")
    print(f"\n  {n_ok} passed, {n_fail} failed out of {len(results)} steps.")

    report_path = ROOT / "data" / "reports" / f"run_full_raceday_{date.replace('-', '_')}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps({"date": date, "generated_at": _utc_now(), "results": results}, indent=2), encoding="utf-8")
    print(f"  Report: {report_path}")

    # ── Integrity check: alert via Telegram on any missing critical artefact ──
    import subprocess as _sp
    _ic = _sp.run(
        [PY, "scripts/ops/velo_integrity_check.py", "--date", date, "--mode", "morning"],
        capture_output=False,
    )
    if _ic.returncode != 0:
        print("  [INTEGRITY FAIL] One or more morning artefacts missing — Telegram alert sent.")

    return 0 if all(r["ok"] or not r["critical"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
