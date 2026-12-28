#!/usr/bin/env python3
"""
VELO Pipeline Integrity Check
==============================
Runs after pipeline completion. Verifies critical artefacts exist for today.
Sends Telegram alert for any missing artefact — no silent failures.

Usage:
    python scripts/ops/velo_integrity_check.py [--date YYYY-MM-DD] [--mode morning|eod|both]

Called automatically at the end of run_full_raceday.py and run_full_raceday_eod.py.
"""

import argparse
import json
import os
import sys
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def _telegram(text: str) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print(f"[INTEGRITY NO-TG]: {text[:120]}")
        return False
    try:
        body = json.dumps({"chat_id": chat_id, "text": text[:4096]}).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception as e:
        print(f"[INTEGRITY TG FAIL]: {e}")
        return False


MORNING_ARTEFACTS = [
    ("velo_prime_verdicts_{date}.json",               "data",         "Morning scoring verdicts"),
    ("racecards_{date}_standard.json",                "data",         "Racecard data"),
    ("sidecar_stack_operator_card_{date}.json",       "data",         "Sidecar operator card"),
    ("dashboard_daily_predictions_{date}.json",       "data",         "Dashboard predictions"),
]

EOD_ARTEFACTS = [
    ("canonical_model_scorecard_{date}.csv",          "data/reports", "Canonical model scorecard"),
    ("canonical_learning_events_{date}.csv",          "data/reports", "Learning events"),
    ("run_full_raceday_eod_{date}.json",              "data/reports", "EOD run report"),
]

# Labels Mission Control accepts as a real source-truth proof (update_mission_control.py
# _KNOWN_SOURCE_LABELS, minus SOURCE_UNKNOWN_BLOCK which is a block, not a proof).
_USABLE_SOURCE_LABELS = frozenset({"RP_MERGED_CLEAN", "RP_MERGED_DEGRADED", "API_CLEAN", "LOCAL_JSON_FALLBACK"})


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def learning_chain(date_str: str) -> list[dict]:
    """Content checks for the learning chain (existence checks passed on nights learning was dead).

    2026-12-15..22: every night the EOD wrote its report, exited 0 and the old existence-only check
    passed, while source truth read UNKNOWN, the council blocked and the nightly runner never ran.
    A learning step that fails is now a failed night.
    """
    d = date_str.replace("-", "_")
    data = ROOT / "data"
    checks: list[dict] = []

    # 1. Source truth. Law: Mission Control derives it from the observability packet only.
    label = "MISSING"
    for p in sorted(data.glob(f"velo_run_observability_{d}_*.json")):
        lab = (_load_json(p) or {}).get("source_truth", "")
        if lab in _USABLE_SOURCE_LABELS:
            label = lab
    checks.append({"label": "Observability packet (source truth)", "file": f"data/velo_run_observability_{d}_*.json",
                   "ok": label != "MISSING", "detail": label})

    # 2. Old VELO WIN/PLACE/LONGSHOT role evaluation joined to results (n=0 hid a profitable lane on 2026-09-01).
    ev = _load_json(data / "reports" / f"old_velo_role_evaluation_{d}.json") or {}
    n_eval = sum(int(m.get("evaluated") or 0) for m in (ev.get("role_metrics") or {}).values())
    checks.append({"label": "Old VELO role evaluation joined to results", "file": f"data/reports/old_velo_role_evaluation_{d}.json",
                   "ok": n_eval > 0, "detail": f"{n_eval} role picks evaluated"})

    # 3. Council + Mission Control gate for this date.
    council = _load_json(data / "council_runs" / f"council_run_{date_str}.json") or {}
    # The runner's own pre-flight reads the DATED file; latest.json only describes the newest date.
    mc_path = data / "mission_control" / f"{date_str}_mission_control.json"
    mc = _load_json(mc_path) or _load_json(data / "mission_control" / "latest.json") or {}
    gate = mc.get("learning_gate_status") if mc.get("date") == date_str else f"MC_DATE_{mc.get('date')}"
    checks.append({
        "label": "Learning gate open (council + Mission Control)", "file": f"data/mission_control/{date_str}_mission_control.json",
        "ok": gate == "OPEN",
        "detail": (f"gate={gate}; council={council.get('council_status')}/{council.get('council_verdict')}; "
                   f"source_truth={mc.get('source_truth')}; reasons={mc.get('gate_reasons')}"),
    })

    # 4. The runner's own verdict. Existence is not enough: a FAIL status file also exists.
    st = _load_json(data / f"nightly_eod_learning_status_{d}.json") or {}
    verdict = str(st.get("verdict") or "MISSING")
    checks.append({
        "label": "Nightly learning runner verdict", "file": f"data/nightly_eod_learning_status_{d}.json",
        "ok": verdict.startswith("PASS"),
        "detail": (f"verdict={verdict}; matched={st.get('matched_races')}/{st.get('prediction_count')}; "
                   f"data_error_rate={st.get('data_error_rate')}"),
    })
    return checks


# (group, what it is, folder, filename pattern). `{d}` = YYYY_MM_DD, `{dash}` = YYYY-MM-DD, `*` = glob.
MANIFEST = [
    ("Scoring", "Frozen verdicts (picks)", "data", "velo_prime_verdicts_{d}.json"),
    ("Scoring", "Run observability packet (source truth)", "data", "velo_run_observability_{d}_*.json"),
    ("Scoring", "Daily run-truth packet", "data", "velo_daily_run_truth_{d}.json"),
    ("Scoring", "Old VELO WIN/PLACE/LONGSHOT card (frozen, morning)", "data/reports", "old_velo_three_option_card_{d}.json"),
    ("Scoring", "MDS Heavy shadow picks", "data/reports", "mds_heavy_shadow_{d}.json"),
    ("Results", "Racing Post results", "data/results", "rp_results_{d}.json"),
    ("Evaluation", "Sigma (Main VELO vs results)", "data/sigma_results", "sigma_results_{d}.json"),
    ("Evaluation", "Old VELO role evaluation (WIN/PLACE/LONGSHOT)", "data/reports", "old_velo_role_evaluation_{d}.json"),
    ("Evaluation", "Canonical model scorecard (every model)", "data/reports", "canonical_model_scorecard_{d}.csv"),
    ("Evaluation", "Canonical learning events", "data/reports", "canonical_learning_events_{d}.csv"),
    ("Learning", "Council run", "data/council_runs", "council_run_{dash}.json"),
    ("Learning", "Mission Control (latest date only)", "data/mission_control", "latest.json"),
    ("Learning", "Nightly learning status", "data", "nightly_eod_learning_status_{d}.json"),
    ("Learning", "Nightly learning events", "data", "nightly_eod_learning_events_{d}.jsonl"),
    ("Learning", "Nightly learning failures", "data", "nightly_eod_learning_failures_{d}.json"),
    ("Run record", "Morning run report", "data/reports", "run_full_raceday_{d}.json"),
    ("Run record", "EOD run report (step by step)", "data/reports", "run_full_raceday_eod_{d}.json"),
    ("Run record", "Daily log (velo_daily.sh)", "data/reports", "velo_daily_{dash}.log"),
    ("Briefs", "EOD LLM brief", "data/reports", "llm_brief_eod_{d}.md"),
]
SUPABASE_POINTERS = [
    ("pipeline_runs", "who scored the day (trigger_source: railway_cron vs manual) and whether it passed"),
    ("velo_verdicts", "durable copy of the day's picks"),
    ("velo_report_artifacts", "durable copy of packets/reports written on ephemeral Railway containers"),
    ("canonical_model_scorecards", "every model's picks and settled outcome"),
    ("velo_learning_events", "persisted learning events (Railway EOD ~21:05 UTC, laptop Step 20F)"),
    ("sigma_audits", "per-race sigma reconciliation"),
]


def write_manifest(date_str: str, checks: list[dict], root: Path | None = None) -> Path:
    """One page: where every artefact for the day lives and whether it is there. Read-only listing."""
    root = root or ROOT  # resolved at call time, never bound at import
    d, dash = date_str.replace("-", "_"), date_str
    rows = []
    for group, what, folder, pattern in MANIFEST:
        pat = pattern.format(d=d, dash=dash)
        hits = sorted((root / folder).glob(pat)) if "*" in pat else ([root / folder / pat] if (root / folder / pat).exists() else [])
        if hits:
            p = hits[-1]
            st = p.stat()
            rows.append({"group": group, "what": what, "path": str(p.relative_to(root)), "status": "OK",
                         "bytes": st.st_size, "modified_utc": datetime.fromtimestamp(st.st_mtime, UTC).strftime("%Y-%m-%d %H:%M")})
        else:
            rows.append({"group": group, "what": what, "path": f"{folder}/{pat}", "status": "MISSING_ARTIFACT",
                         "bytes": 0, "modified_utc": ""})
    out = root / "data" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    payload = {"date": date_str, "artifacts": rows, "checks": checks, "supabase": [{"table": t, "holds": h} for t, h in SUPABASE_POINTERS]}
    (out / f"eod_manifest_{d}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    lines = [f"# EOD manifest — {date_str}", "", "Where everything for this day lives. `MISSING_ARTIFACT` = expected, not found.", "",
             "| Group | What | Path | Status | Modified (UTC) |", "|---|---|---|---|---|"]
    lines += [f"| {r['group']} | {r['what']} | `{r['path']}` | {r['status']} | {r['modified_utc']} |" for r in rows]
    lines += ["", "## Checks", "", "| Result | Check | Detail |", "|---|---|---|"]
    lines += [f"| {'PASS' if c['ok'] else '**FAIL**'} | {c['label']} | {c.get('detail', '')} |" for c in checks]
    lines += ["", "## Supabase", "", "| Table | Holds |", "|---|---|"] + [f"| `{t}` | {h} |" for t, h in SUPABASE_POINTERS]
    md = out / f"eod_manifest_{d}.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md


def check(date_str: str, mode: str) -> dict:
    # date_str = YYYY-MM-DD → underscore form = YYYY_MM_DD (used in all VELO filenames)
    datenodash = date_str.replace("-", "_")

    checks = []
    if mode in ("morning", "both"):
        for pattern, folder, label in MORNING_ARTEFACTS:
            fname = pattern.format(date=datenodash)
            path = ROOT / folder / fname
            exists = path.exists() and path.stat().st_size > 100
            checks.append({"label": label, "file": fname, "ok": exists})

    if mode in ("eod", "both"):
        for pattern, folder, label in EOD_ARTEFACTS:
            fname = pattern.format(date=datenodash)
            path = ROOT / folder / fname
            exists = path.exists() and path.stat().st_size > 100
            checks.append({"label": label, "file": fname, "ok": exists})
        checks.extend(learning_chain(date_str))

    failures = [c for c in checks if not c["ok"]]
    return {"date": date_str, "mode": mode, "checks": checks, "failures": failures}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--mode", default="both", choices=["morning", "eod", "both"])
    parser.add_argument("--no-telegram", action="store_true", help="Print the alert but do not send it")
    args = parser.parse_args()

    result = check(args.date, args.mode)
    failures = result["failures"]

    print(f"\n=== VELO Integrity Check {args.date} ({args.mode}) ===")
    for c in result["checks"]:
        status = "PASS" if c["ok"] else "FAIL"
        print(f"  {status:4}  {c['label']}" + (f" — {c['detail']}" if c.get("detail") else ""))

    if args.mode in ("eod", "both"):
        print(f"  Manifest: {write_manifest(args.date, result['checks']).relative_to(ROOT)}")

    if failures:
        lines = [f"[VELO INTEGRITY FAIL] {args.date} {args.mode.upper()}"]
        for f in failures:
            lines.append(f"  FAILED: {f['label']} ({f['file']})" + (f" — {f['detail']}" if f.get("detail") else ""))
        lines.append("See data/reports/eod_manifest_" + args.date.replace("-", "_") + ".md. Run the pipeline step manually to repair.")
        alert = "\n".join(lines)
        print(f"\n{alert}\n")
        if not args.no_telegram:
            _telegram(alert)
        sys.exit(1)
    else:
        print(f"\n  ALL PASS — {len(result['checks'])} artefacts verified.\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
