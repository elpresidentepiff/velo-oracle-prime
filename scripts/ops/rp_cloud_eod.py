#!/usr/bin/env python3
"""Cloud-owned Racing Post results capture and governed EOD handoff.

Railway cron containers do not share the morning worker's filesystem.  This
entrypoint reconstructs the exact scored race universe from durable Supabase
morning truth, converts the preserved Racing Post racecard URLs to results
URLs, captures and parses the RP HTML with the existing cloud credentials and
browser profile, and then invokes the canonical EOD orchestrator.

No alternate racing source is used.  No scoring, model, weight, gate, staking,
or execution-mode behaviour is changed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ops.build_racing_post_racecard_url_list import _is_uk_ire_slug, _venue_slug_from_url  # noqa: E402
from scripts.ops.bounded_subprocess import StepTimeout, run_bounded, timeout_from_env  # noqa: E402
from scripts.ops.eod_replay_hold import HELD_EOD_DATES  # noqa: E402
from scripts.ops.persist_daily_artifacts import TEXT_PAYLOAD_KEY  # noqa: E402

LONDON = ZoneInfo("Europe/London")
PROFILE = ROOT / "data" / "browser_profiles" / "racing_post_account"
RAW = ROOT / "data" / "racing_post_account_raw"
URL_LIST_ROOT = ROOT / "data" / "racing_post_url_lists"
REPORT_ARTIFACT_PREFIXES = ("data/", "app/static/dashboard/")

MANDATORY_EOD_STEPS = {
    "Step 12: Results + sigma reconciliation",
    "Step 12B: Multi-model sigma",
    "Step 13: Ingest results to horse runs",
    "Step 15: Update Mission Control",
    "Step 16b: VELO Council",
    "Step 16c: LLM End-of-Day Report",
    "Step 16d: Mission Control final refresh (post-council)",
    "Step 20: Nightly EOD learning runner",
    "Step 20C: Canonical scorecard rebuild (results-aware)",
    "Step 20D: Canonical scorecard persist (post-results)",
    "Step 20E: Canonical learning events build + persist",
    "Step 20F: Persist nightly learning events (velo_learning_events)",
    "Step 22: Persist daily artifacts (council, MC, ledger, reports)",
}


def _supabase() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SERVICE_KEY", "")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and Supabase service key are required")
    return url, key


def _get(table: str, params: dict[str, str]) -> list[dict]:
    url, key = _supabase()
    response = requests.get(
        f"{url}/rest/v1/{table}",
        params=params,
        headers={"apikey": key, "Authorization": f"Bearer {key}"},
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise RuntimeError(f"Unexpected Supabase payload for {table}: {type(payload).__name__}")
    return payload


def _chunks(values: list[str], size: int = 40) -> list[list[str]]:
    return [values[offset : offset + size] for offset in range(0, len(values), size)]


def _results_url(source_url: str, race_id: str) -> str | None:
    url = (source_url or "").strip()
    if "/racecards/" not in url:
        return None
    result = url.replace("/racecards/", "/results/").rstrip("/")
    if not result.endswith(f"/{race_id}"):
        return None
    return result


def _top_pick_name(verdict: dict) -> str | None:
    full = verdict.get("full_analysis") or {}
    predictions = (full.get("predictions") or []) if isinstance(full, dict) else []
    top_id = str(verdict.get("top_rank_horse_id") or "")
    for row in predictions:
        if not isinstance(row, dict):
            continue
        if str(row.get("horse_id") or row.get("id") or "") == top_id:
            return row.get("horse") or row.get("name") or row.get("horse_name")
    return None


def _safe_artifact_path(source_path: str) -> Path | None:
    normal = (source_path or "").replace("\\", "/").lstrip("/")
    if ".." in Path(normal).parts or not normal.startswith(REPORT_ARTIFACT_PREFIXES):
        return None
    target = (ROOT / normal).resolve()
    try:
        target.relative_to(ROOT.resolve())
    except ValueError:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/rp_cloud_eod.py')
        return None
    return target


def _hydrate_runner_snapshots(date_str: str) -> dict[str, Any]:
    """Restore the morning's runner snapshots from Supabase (read-only, no rescoring).

    Step 12C (place stack) and the Council's data auditor read ``data/runner_snapshots_<date>_*.jsonl``, which the
    morning container wrote and this clean container does not have. Without it the day is labelled MISSING_SNAPSHOTS
    (a learning-gate blocker) although ``runner_prediction_snapshots`` holds the rows. Never fatal: when the table has
    nothing for the date the Council must still be able to say so.
    """
    try:
        from scripts.ops.sync_runner_snapshots_from_supabase import hydrate_runner_snapshots

        return hydrate_runner_snapshots(date_str, ROOT / "data")
    except Exception as exc:  # noqa: BLE001 - the hydrate must never take the EOD down
        return {"status": "HYDRATION_ERROR", "date": date_str, "error": f"{type(exc).__name__}: {exc}"}


def _rebuild_daily_run_truth(date_str: str) -> dict[str, Any]:
    """Rebuild the morning's daily run-truth packet from Supabase (read-only, never fatal).

    Mission Control reads ``data/velo_daily_run_truth_<date>.json`` and blocks learning with
    GATE_PIPELINE_TRUTH_MISSING when it is absent. The morning scoring container writes that file to its own disk
    and this clean container never sees it, so every cloud night read MISSING although ``pipeline_runs`` and
    ``velo_verdicts`` hold the truth. The watchdog that writes the packet classifies only from those Supabase rows,
    so rebuilding it here gives the same verdict the morning would have: a manual, failed or verdict-less day still
    blocks; nothing is made easier. When it cannot be built the file stays absent and the gate stays BLOCKED.
    """
    try:
        ops_dir = str(Path(__file__).resolve().parent)
        if ops_dir not in sys.path:
            sys.path.insert(0, ops_dir)
        from velo_daily_run_truth_watchdog import write_report

        report = write_report(date_str)
        return {"status": report.get("status"), "issues": report.get("issues", []), "date": date_str}
    except Exception as exc:  # noqa: BLE001 - the rebuild must never take the EOD down
        return {"status": "RUN_TRUTH_REBUILD_ERROR", "date": date_str, "error": f"{type(exc).__name__}: {exc}"}


def _hydrate_report_artifacts(date_str: str) -> int:
    rows = _get(
        "velo_report_artifacts",
        {
            "select": "artifact_type,source_path,payload",
            "run_date": f"eq.{date_str}",
            "order": "persisted_at.asc",
        },
    )
    written = 0
    for row in rows:
        # The verdict backup is rebuilt above from the latest durable verdict rows.
        # Never replace it with an older report-artifact snapshot.
        if row.get("artifact_type") == "velo_prime_verdicts":
            continue
        target = _safe_artifact_path(str(row.get("source_path") or ""))
        if target is None or row.get("payload") is None:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = row["payload"]
        # CSV / JSONL inputs of the scorecard rebuild are stored whole under one key (see
        # persist_daily_artifacts.TEXT_REPORTS) and must come back exactly as written, not re-serialised.
        if isinstance(payload, dict) and isinstance(payload.get(TEXT_PAYLOAD_KEY), str):
            target.write_text(payload[TEXT_PAYLOAD_KEY], encoding="utf-8", newline="")
        else:
            target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        written += 1
    return written


def _write_international_list(date_str: str, races: list[dict], scored_race_ids: set[str]) -> int:
    """Rebuild the morning's international URL list, which stays on the morning container's disk.

    The canonical scorecard reads it to leave overseas races out of the day's result completeness check. Without it
    one overseas race marks every UK/IRE row RESULT_SOURCE_INCOMPLETE (2026-12-26, 2026-12-27). A scored race is
    never listed, and a race with no usable URL is not listed, so neither can loosen the check.
    """
    urls = []
    for race in races:
        if str(race.get("race_id") or "") in scored_race_ids:
            continue
        raw = race.get("raw") or {}
        url = str(raw.get("source_url") or raw.get("final_url") or "").strip()
        slug = _venue_slug_from_url(url)
        if slug and not _is_uk_ire_slug(slug):
            urls.append(url)
    path = URL_LIST_ROOT / f"rp_racecards_{date_str}_intl.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{url}\n" for url in sorted(urls)), encoding="utf-8")
    return len(urls)


def prepare_cloud_eod_inputs(date_str: str) -> dict[str, Any]:
    """Materialize the exact scored race universe from durable morning truth."""
    races = _get(
        "races",
        {
            "select": "race_id,course,date,time,raw",
            "date": f"eq.{date_str}",
            "order": "time.asc",
        },
    )
    if not races:
        raise RuntimeError(f"No Supabase races found for {date_str}")

    race_by_id = {str(row.get("race_id") or ""): row for row in races if row.get("race_id")}
    verdict_rows: list[dict] = []
    select = (
        "race_id,top_rank_horse_id,velo_prime_prob,decision_tier,confidence_level,"
        "generated_at,full_analysis,assigned_product,predicted_field_size,race_type"
    )
    for chunk in _chunks(sorted(race_by_id)):
        verdict_rows.extend(
            _get(
                "velo_verdicts",
                {"select": select, "race_id": f"in.({','.join(chunk)})"},
            )
        )
    latest: dict[str, dict] = {}
    for row in verdict_rows:
        race_id = str(row.get("race_id") or "")
        if not race_id:
            continue
        if race_id not in latest or str(row.get("generated_at") or "") > str(
            latest[race_id].get("generated_at") or ""
        ):
            latest[race_id] = row
    if not latest:
        raise RuntimeError(f"No scored velo_verdicts found for Supabase races on {date_str}")

    standard_cards: list[dict] = []
    backup_verdicts: list[dict] = []
    result_urls: list[str] = []
    missing: list[str] = []
    for race_id in sorted(latest, key=lambda rid: str(race_by_id.get(rid, {}).get("time") or "")):
        race = race_by_id.get(race_id)
        if not race:
            missing.append(f"{race_id}:MISSING_RACE_ROW")
            continue
        raw = race.get("raw") or {}
        source_url = raw.get("source_url") or raw.get("final_url") or ""
        result_url = _results_url(str(source_url), race_id)
        if not result_url:
            missing.append(f"{race_id}:MISSING_OR_INVALID_RP_URL")
            continue
        standard_cards.append(raw)
        result_urls.append(result_url)
        verdict = latest[race_id]
        top_pick_name = _top_pick_name(verdict)
        if not top_pick_name:
            missing.append(f"{race_id}:TOP_PICK_NAME_MISSING")
            continue
        backup_verdicts.append(
            {
                "race_id": race_id,
                "course": race.get("course") or raw.get("course") or "",
                "off_time": raw.get("off_time") or str(race.get("time") or ""),
                "top": {
                    "horse": top_pick_name,
                    "horse_id": verdict.get("top_rank_horse_id"),
                },
                "tier": verdict.get("decision_tier"),
                "assigned_product": verdict.get("assigned_product"),
                "signal_stack": {"vp": verdict.get("velo_prime_prob")},
            }
        )

    if missing or len(result_urls) != len(latest):
        raise RuntimeError(
            f"Cloud EOD race-universe gate failed: scored={len(latest)} urls={len(result_urls)} "
            f"missing={missing[:10]}"
        )

    date_tag = date_str.replace("-", "_")
    racecard_path = ROOT / "data" / f"racecards_{date_tag}_standard.json"
    verdict_path = ROOT / "data" / f"velo_prime_verdicts_{date_tag}.json"
    url_path = URL_LIST_ROOT / f"rp_results_{date_str}.txt"
    racecard_path.parent.mkdir(parents=True, exist_ok=True)
    URL_LIST_ROOT.mkdir(parents=True, exist_ok=True)
    racecard_path.write_text(json.dumps(standard_cards, indent=2), encoding="utf-8")
    verdict_path.write_text(json.dumps(backup_verdicts, indent=2), encoding="utf-8")
    url_path.write_text("\n".join(result_urls) + "\n", encoding="utf-8")
    hydrated = _hydrate_report_artifacts(date_str)
    international = _write_international_list(date_str, races, set(latest))

    return {
        "date": date_str,
        "races_available": len(races),
        "scored_races": len(latest),
        "results_urls": len(result_urls),
        "report_artifacts_hydrated": hydrated,
        "international_races_listed": international,
        "racecard_path": str(racecard_path.relative_to(ROOT)),
        "verdict_path": str(verdict_path.relative_to(ROOT)),
        "url_list": str(url_path.relative_to(ROOT)),
        "source": "Supabase morning RP truth -> Racing Post results HTML",
    }


# Railway skips a cron run while the previous one is still running, so one hung night would block
# every night after it. Each step is bounded and stopped with everything it started.
_CAPTURE_TIMEOUT_SECONDS = 1800
_PARSE_TIMEOUT_SECONDS = 900
_EOD_SEQUENCE_TIMEOUT_SECONDS = 5400


def _run(label: str, command: list[str], *, timeout: float, env: dict[str, str] | None = None) -> None:
    print(f"\n[CLOUD-EOD] {label}: {' '.join(command)}", flush=True)
    child_env = os.environ.copy()
    child_env.update(env or {})
    try:
        returncode = run_bounded(label, command, cwd=ROOT, env=child_env, timeout=timeout)
    except StepTimeout as exc:
        raise RuntimeError(f"{exc} (with every process it started)") from exc
    if returncode:
        raise RuntimeError(f"{label} failed with exit code {returncode}")


def _login() -> None:
    from playwright.sync_api import sync_playwright

    from scripts.ops.rp_cloud_probe import cloud_login

    PROFILE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        context = playwright.firefox.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=True,
            viewport={"width": 1400, "height": 1000},
            firefox_user_prefs={"gfx.webrender.enabled": False, "gfx.webrender.all": False},
        )
        result = cloud_login(context)
        context.close()
    if result.get("status") != "PASS":
        raise RuntimeError(f"Racing Post cloud login failed: {result.get('reason') or result}")


def _verify_eod_report(date_str: str) -> dict[str, Any]:
    path = ROOT / "data" / "reports" / f"run_full_raceday_eod_{date_str.replace('-', '_')}.json"
    if not path.exists():
        raise RuntimeError(f"EOD report missing: {path}")
    report = json.loads(path.read_text(encoding="utf-8"))
    by_name = {row.get("step"): row for row in report.get("results") or []}
    missing = sorted(MANDATORY_EOD_STEPS - set(by_name))
    failed = sorted(step for step in MANDATORY_EOD_STEPS if step in by_name and not by_name[step].get("ok"))
    if missing or failed:
        raise RuntimeError(f"Mandatory EOD postcondition failed: missing={missing} failed={failed}")
    return {"report": str(path.relative_to(ROOT)), "mandatory_steps_passed": len(MANDATORY_EOD_STEPS)}


def _verify_pipeline_run(date_str: str) -> dict[str, Any]:
    rows = _get(
        "pipeline_runs",
        {
            "select": "id,status,run_state,source_date,started_at,finished_at,commit_sha,environment",
            "service_name": "eq.velo-results-sigma",
            "source_date": f"eq.{date_str}",
            "order": "started_at.desc",
            "limit": "1",
        },
    )
    if not rows or rows[0].get("status") != "PASS" or rows[0].get("run_state") != "completed":
        raise RuntimeError(f"Durable Sigma pipeline run not PASS/completed for {date_str}: {rows}")
    return rows[0]


def select_catch_up_days(rows: list[dict], today: str, lookback_days: int) -> list[str]:
    """Past race days that were scored for UK/IRE but never settled at all, oldest first.

    A day counts only when it had scored races and has zero UK sigma rows: a whole-day miss
    (a failed 21:00 run). Partial days (a void or abandoned race) are left alone. Today is
    never a catch-up day; it is settled by the normal run.
    """
    from datetime import date, timedelta

    first = (date.fromisoformat(today) - timedelta(days=lookback_days)).isoformat()
    days = {
        str(r.get("day"))
        for r in rows
        if first <= str(r.get("day")) < today
        and str(r.get("day")) not in HELD_EOD_DATES
        and int(r.get("uk_verdict_races") or 0) > 0
        and int(r.get("uk_sigma_rows") or 0) == 0
    }
    return sorted(days)


def _missing_settlement_days(today: str, lookback_days: int) -> list[str]:
    rows = _get(
        "world_day_status",
        {"select": "day,uk_verdict_races,uk_sigma_rows", "order": "day.asc", "limit": "400"},
    )
    return select_catch_up_days(rows, today, lookback_days)


def _capture_and_parse_results(date_str: str, preparation: dict[str, Any]) -> None:
    _run(
        "capture RP results pages",
        [
            sys.executable,
            "scripts/ops/racing_post_account_collector.py",
            "capture",
            "--url-list",
            str(ROOT / preparation["url_list"]),
            "--date",
            f"rp-results-{date_str}",
            "--profile-dir",
            str(PROFILE),
            "--output-dir",
            str(RAW),
            "--delay-seconds",
            os.getenv("RP_CLOUD_CAPTURE_DELAY_SECONDS", "1.5"),
            "--execute",
        ],
        timeout=timeout_from_env("EOD_CAPTURE_TIMEOUT_SECONDS", _CAPTURE_TIMEOUT_SECONDS),
    )
    _run(
        "parse RP results pages",
        [
            sys.executable,
            "scripts/ops/parse_rp_results_capture.py",
            "--date",
            date_str,
            "--capture-date",
            f"rp-results-{date_str}",
            "--execute",
        ],
        timeout=timeout_from_env("EOD_PARSE_TIMEOUT_SECONDS", _PARSE_TIMEOUT_SECONDS),
    )


def _canonical_events_exist(date_str: str) -> bool:
    return bool(_get("canonical_learning_events", {"select": "id", "run_date": f"eq.{date_str}", "limit": "1"}))


def _verify_canonical_learning(date_str: str) -> None:
    """Fail the night if the official learning table has nothing for the day, and record it in pipeline_runs.

    Steps 20C-20E exit 0 even when they write no events, so their exit codes cannot show this.
    """
    found = _canonical_events_exist(date_str)
    error = None if found else f"CANONICAL_LEARNING_EMPTY:{date_str}"
    url, key = _supabase()
    now = datetime.now(LONDON).isoformat()
    requests.post(
        f"{url}/rest/v1/pipeline_runs",
        json={
            "service_name": "velo-canonical-learning",
            "run_type": "canonical_learning_check",
            "source_date": date_str,
            "started_at": now,
            "finished_at": now,
            "run_state": "completed",
            "status": "PASS" if found else "FAIL",
            "error_message": error,
            "commit_sha": os.getenv("RAILWAY_GIT_COMMIT_SHA", "")[:8] or None,
            "trigger_source": "railway_cron",
        },
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Prefer": "return=minimal"},
        timeout=60,
    ).raise_for_status()
    if error:
        raise RuntimeError(error)


def _canonical_repair_days(today: str, lookback_days: int) -> list[str]:
    """Past days that were settled but left the official learning table empty, oldest first."""
    from datetime import date, timedelta

    first = (date.fromisoformat(today) - timedelta(days=lookback_days)).isoformat()
    rows = _get(
        "world_day_status",
        {"select": "day,uk_verdict_races,uk_sigma_rows", "order": "day.asc", "limit": "400"},
    )
    return [
        str(r["day"])
        for r in rows
        if first <= str(r.get("day")) < today
        and str(r.get("day")) not in HELD_EOD_DATES
        and int(r.get("uk_verdict_races") or 0) > 0
        and int(r.get("uk_sigma_rows") or 0) > 0
        and not _canonical_events_exist(str(r["day"]))
    ]


def _repair_canonical_day(date_str: str, args: argparse.Namespace) -> dict[str, Any]:
    """Re-run only the canonical learning steps (20C-20E). Sigma, Telegram and model state are not touched."""
    print(f"VELO CLOUD CANONICAL REPAIR — {date_str}", flush=True)
    preparation = prepare_cloud_eod_inputs(date_str)
    preparation["runner_snapshots"] = _hydrate_runner_snapshots(date_str)
    print(json.dumps({"preparation": preparation}, indent=2), flush=True)
    if not args.execute:
        return {"date": date_str, "status": "PLAN_ONLY"}

    _capture_and_parse_results(date_str, preparation)
    csv = ROOT / "data" / "reports" / f"canonical_model_scorecard_{date_str.replace('-', '_')}.csv"
    for label, script, extra in (
        ("canonical scorecard rebuild", "build_canonical_model_scorecard.py", []),
        ("canonical scorecard persist", "persist_canonical_model_scorecard.py", ["--csv", str(csv), "--execute"]),
        ("canonical learning events", "build_canonical_learning_events.py", ["--execute"]),
    ):
        _run(label, [sys.executable, f"scripts/ops/{script}", "--date", date_str, *extra], timeout=900)
    _verify_canonical_learning(date_str)
    return {"date": date_str, "status": "PASS", "mode": "CANONICAL_REPAIR"}


def _settle_day(date_str: str, args: argparse.Namespace) -> dict[str, Any]:
    if date_str in HELD_EOD_DATES:
        raise RuntimeError(f"EOD_REPLAY_HELD:{date_str}: isolated learning review required")
    print(f"VELO CLOUD RP EOD — {date_str}", flush=True)
    print("executor=Railway source=RacingPost-HTML durable_truth=Supabase", flush=True)
    preparation = prepare_cloud_eod_inputs(date_str)
    preparation["runner_snapshots"] = _hydrate_runner_snapshots(date_str)
    preparation["daily_run_truth"] = _rebuild_daily_run_truth(date_str)
    print(json.dumps({"preparation": preparation}, indent=2), flush=True)
    if not args.execute:
        print("[CLOUD-EOD] PLAN_ONLY — capture and EOD were not executed", flush=True)
        return {"date": date_str, "status": "PLAN_ONLY"}

    _capture_and_parse_results(date_str, preparation)
    eod_command = [
        sys.executable,
        "scripts/ops/run_full_raceday_eod.py",
        "--date",
        date_str,
        "--execute",
        "--skip-results-capture",
    ]
    if not args.include_passport_refresh:
        eod_command.append("--skip-passport-refresh")
    if args.no_notify:
        eod_command.append("--no-notify")
    _run(
        "canonical EOD sequence",
        eod_command,
        env={"TRIGGER_SOURCE": "railway_cron", "VELO_EXECUTION_MODE": "SIM"},
        timeout=timeout_from_env("EOD_SEQUENCE_TIMEOUT_SECONDS", _EOD_SEQUENCE_TIMEOUT_SECONDS),
    )
    report = _verify_eod_report(date_str)
    pipeline = _verify_pipeline_run(date_str)
    _verify_canonical_learning(date_str)
    print(json.dumps({"status": "PASS", "eod": report, "pipeline_run": pipeline}, indent=2), flush=True)
    print(f"[CLOUD-EOD] PASS — governed EOD completed for {date_str}", flush=True)
    return {"date": date_str, "status": "PASS"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=None, help="Race date YYYY-MM-DD; defaults to London today")
    parser.add_argument("--execute", action="store_true", help="Capture RP results and run canonical EOD")
    parser.add_argument("--no-notify", action="store_true")
    parser.add_argument("--include-passport-refresh", action="store_true")
    parser.add_argument(
        "--catch-up-days",
        type=int,
        default=int(os.getenv("EOD_CATCH_UP_DAYS", "14")),
        help="Also settle any of the last N days that were scored but never settled (0 turns it off)",
    )
    parser.add_argument(
        "--backfill-only",
        action="store_true",
        default=os.getenv("EOD_BACKFILL_ONLY") == "1",
        help="Settle only the missed past days; leave today for the 21:00 run",
    )
    args = parser.parse_args()
    today = args.date or datetime.now(LONDON).date().isoformat()

    catch_up: list[str] = []
    if args.catch_up_days > 0 and not args.date:
        try:
            catch_up = _missing_settlement_days(today, args.catch_up_days)
        except Exception as exc:  # noqa: BLE001 - finding the backlog must never stop tonight's settlement
            print(f"[CLOUD-EOD] catch-up lookup failed: {type(exc).__name__}: {exc}", flush=True)
    if args.date in HELD_EOD_DATES:
        print(f"[CLOUD-EOD] EOD_REPLAY_HELD:{args.date}", flush=True)
        return 1
    catch_up = [day for day in catch_up if day not in HELD_EOD_DATES]
    repair: list[str] = []
    if args.catch_up_days > 0 and not args.date:
        try:
            repair = [d for d in _canonical_repair_days(today, args.catch_up_days) if d not in catch_up]
        except Exception as exc:  # noqa: BLE001 - finding the backlog must never stop tonight's settlement
            print(f"[CLOUD-EOD] canonical repair lookup failed: {type(exc).__name__}: {exc}", flush=True)
    days = repair + catch_up + ([] if args.backfill_only or today in HELD_EOD_DATES else [today])
    print(json.dumps({"settle": days, "catch_up": catch_up, "canonical_repair": repair, "today": today}), flush=True)
    if not days:
        print("[CLOUD-EOD] nothing to settle", flush=True)
        return 0

    if args.execute:
        _login()
    outcomes: list[dict[str, Any]] = []
    for day in days:
        try:
            outcomes.append((_repair_canonical_day if day in repair else _settle_day)(day, args))
        except Exception as exc:  # noqa: BLE001 - one bad day must not stop the others
            print(f"[CLOUD-EOD] FAIL {day}: {type(exc).__name__}: {exc}", flush=True)
            outcomes.append({"date": day, "status": "FAIL", "error": f"{type(exc).__name__}: {exc}"[:300]})
    print(json.dumps({"summary": outcomes}, indent=2), flush=True)
    return 0 if all(o["status"] in ("PASS", "PLAN_ONLY") for o in outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
