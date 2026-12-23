#!/usr/bin/env python3
"""
build_canonical_learning_events.py

Derives canonical learning events from public.canonical_model_scorecards
ONLY (Supabase, read-only for the source). No dirty-repo reads, no
dashboard reads, no ad-hoc local artifacts for model truth.

Default is --dry-run. --execute required to write, and only to
public.canonical_learning_events.

Usage:
  PYTHONPATH=. python scripts/ops/build_canonical_learning_events.py --date 2026-07-05 --dry-run
  PYTHONPATH=. python scripts/ops/build_canonical_learning_events.py --date 2026-07-05 --execute
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from scripts.ops.eod_replay_hold import HELD_EOD_DATES
from src.velo.learning.preoff_truth import governed_performance_row

ROOT = Path(__file__).resolve().parents[2]

EVENT_TYPE_MAP = {
    "MODEL_HIT_POLICY_BLOCKED": "VALUE_DISCOVERY_POLICY_BLOCKED",
    "MODEL_HIT_POLICY_ALLOWED": "MODEL_HIT_POLICY_ALLOWED_SHADOW",
    "MODEL_MISS_POLICY_ALLOWED": "POLICY_FALSE_POSITIVE",
    "MODEL_MISS_POLICY_BLOCKED": "MODEL_MISS_POLICY_BLOCKED",
    "PROXY_NOT_A_MODEL_CLAIM": "PROXY_CONTEXT_ONLY",
    "TIE_UNRESOLVED": "RANKING_INTEGRITY_BUG",
    "MODEL_HIT": "MODEL_HIT_NO_POLICY_LAYER",
    "MODEL_MISS": "MODEL_MISS_NO_POLICY_LAYER",
    # Added 2026-08-02. These three classes were produced daily by the scorecard
    # builder but were absent from this map, so 6,020 of the canonical table's
    # 16,249 rows (37%) collapsed into a single "UNCLASSIFIED" bucket carrying no
    # meaning. All remain non-promotable (promotion_eligible is hardcoded False
    # for every event); naming them only makes the ledger legible.
    #   SHADOW_INTENT_SIGNAL 4357 · RUNTIME_RACEDAY_MODEL_SUGGESTION 1647
    #   MODEL_HIT_POLICY_CLEARED 16
    "SHADOW_INTENT_SIGNAL": "SHADOW_INTENT_CONTEXT_ONLY",
    "RUNTIME_RACEDAY_MODEL_SUGGESTION": "RUNTIME_SUGGESTION_CONTEXT_ONLY",
    "MODEL_HIT_POLICY_CLEARED": "MODEL_HIT_POLICY_CLEARED_SHADOW",
    "NON_RUNNER_VOID": "NON_RUNNER_VOID",
    "UNSETTLED_UNKNOWN": "UNSETTLED_UNKNOWN",
    "TERMINAL_LOSS": "TERMINAL_LOSS",
    "PRICE_UNAVAILABLE": "PRICE_UNAVAILABLE_CONTEXT_ONLY",
}

EVENT_CONFLICT_COLUMNS = ("event_identity_key",)

CSV_COLUMNS = [
    "run_date", "race_id", "model_name", "lane_name", "horse", "horse_id",
    "source_scorecard_id", "event_identity_key", "source_field", "rank", "score", "sp_dec",
    "captured_odds_dec", "odds_capture_ts", "price_source", "settled_sp_dec",
    "bsp_dec", "odds_timestamp_before_off", "result_position", "win", "frame",
    "subject_outcome_code", "subject_outcome_status", "subject_is_non_runner", "settlement_status",
    "stake_void", "result_source_hash", "result_source_complete",
    "official_evaluation_eligible", "dashboard_metrics_eligible",
    "evaluation_ineligible_reason", "truth_contract_version",
    "policy_decision", "stake_authorised",
    "dashboard_visible", "learning_class", "event_type", "promotion_eligible",
    "promotion_block_reason", "lesson", "evidence", "generated_from_commit",
]


def _get_commit_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    except Exception:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/build_canonical_learning_events.py')
        return "UNKNOWN"


def _sb_get(path: str, page_size: int = 1000) -> list[dict]:
    """Paginated Supabase REST GET.

    PostgREST caps an unranged response at its configured max (1000 here), and
    returns the truncated page with no error. A single unpaginated request
    therefore read only the first 1000 of 2026-07-31's 1811 scorecard rows and
    silently dropped 811 -- skewing the event mix to almost entirely
    MODEL_MISS_NO_POLICY_LAYER because the rows carrying SHADOW_INTENT_SIGNAL
    and MODEL_HIT_POLICY_BLOCKED fell past the cut. Page until a short page
    comes back.
    """
    try:
        from dotenv import load_dotenv
        load_dotenv(str(ROOT / ".env"))
    except Exception:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/build_canonical_learning_events.py')
        pass
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY")
    if not url or not key:
        return []
    out: list[dict] = []
    offset = 0
    while True:
        req = urllib.request.Request(
            url + "/rest/v1" + path,
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Range-Unit": "items",
                "Range": f"{offset}-{offset + page_size - 1}",
            },
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            chunk = json.loads(r.read().decode())
        if not isinstance(chunk, list):
            return chunk
        out.extend(chunk)
        if len(chunk) < page_size:
            return out
        offset += page_size


def _sb_delete_by_date(date: str) -> tuple[int, str | None]:
    """Delete all canonical_learning_events rows for a run_date. Returns (deleted_count, error)."""
    try:
        from dotenv import load_dotenv
        load_dotenv(str(ROOT / ".env"))
    except Exception:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/build_canonical_learning_events.py')
        pass
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY")
    if not url or not key:
        return 0, "SUPABASE_URL/KEY not configured"
    req = urllib.request.Request(
        url + f"/rest/v1/canonical_learning_events?run_date=eq.{date}",
        method="DELETE",
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Prefer": "return=representation",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            deleted = json.load(response)
        return len(deleted) if isinstance(deleted, list) else 0, None
    except urllib.error.HTTPError as e:
        return 0, f"HTTP {e.code}: {e.read().decode()[:500]}"
    except Exception as e:
        return 0, str(e)


def _sb_insert_new(rows: list[dict]) -> tuple[int, str | None]:
    try:
        from dotenv import load_dotenv
        load_dotenv(str(ROOT / ".env"))
    except Exception:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/build_canonical_learning_events.py')
        pass
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY")
    if not url or not key:
        return 0, "SUPABASE_URL/KEY not configured"
    req = urllib.request.Request(
        url + "/rest/v1/canonical_learning_events?select=event_identity_key&on_conflict="
        + ",".join(EVENT_CONFLICT_COLUMNS),
        data=json.dumps(rows).encode("utf-8"), method="POST",
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "Prefer": "resolution=ignore-duplicates,return=representation"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            inserted = json.load(response)
        if not isinstance(inserted, list):
            return 0, "Invalid insert response for canonical learning events"
        return len(inserted), None
    except urllib.error.HTTPError as e:
        return 0, f"HTTP {e.code}: {e.read().decode()[:500]}"
    except Exception as e:
        return 0, str(e)


def _preflight(date: str) -> list[dict]:
    rows = _sb_get(f"/canonical_model_scorecards?select=*&run_date=eq.{date}")
    if len(rows) < 1:
        raise SystemExit(f"NEEDS_OPERATOR_EXECUTE: no canonical_model_scorecards rows for {date}")
    races = {r["race_id"] for r in rows}
    llr = [r for r in rows if r.get("race_id") == "922118" and r.get("horse") == "Little Lady Rock"]
    if date == "2026-07-05":
        if len(rows) != 374 or len(races) != 22:
            raise SystemExit(f"NEEDS_OPERATOR_EXECUTE: expected 374 rows/22 races, got {len(rows)}/{len(races)}")
        lane_a = [r for r in llr if r["model_name"] == "NEW_BUILD_LANE_A_MODEL"]
        if not lane_a or lane_a[0]["rank"] != 1 or lane_a[0]["policy_decision"] != "NO_EDGE":
            raise SystemExit("NEEDS_OPERATOR_EXECUTE: Little Lady Rock Lane A preflight facts not confirmed")
    return rows


def _lesson_for(row: dict) -> str:
    learning_class = row.get("learning_class")
    horse = row.get("horse")
    model = row.get("model_name")
    sp = row.get("sp_dec")
    if learning_class == "MODEL_HIT_POLICY_BLOCKED":
        return (
            f"{model} ranked {horse} (SP {sp}) as its top selection and it won -- "
            f"a real value-discovery signal -- but policy_v1 classified the pick "
            f"'{row.get('policy_decision')}' and did not clear it for any authorised action. "
            f"This is New Build value discovery, shadow evidence only, not staking profit, not promotion."
        )
    if learning_class == "PROXY_NOT_A_MODEL_CLAIM":
        return f"{model} is a feature-engineering input, not a calibrated model output -- context only, never a model claim."
    if learning_class == "TIE_UNRESOLVED":
        return f"{model}'s ranking field produced a tie for this race -- no principled top pick exists; a ranking-integrity bug, not a prediction."
    if learning_class == "NON_RUNNER_VOID":
        return f"{model}'s selection {horse} was a verified non-runner; the stake and outcome are void, never a model miss."
    if learning_class == "UNSETTLED_UNKNOWN":
        return f"{model}'s selection {horse} has no complete recognised result; evaluation remains unsettled and fails closed."
    if learning_class == "TERMINAL_LOSS":
        return f"{model}'s selection {horse} started and recorded terminal outcome {row.get('result_position')}; this is a settled loss, never a void."
    if learning_class == "MODEL_HIT":
        return f"{model} picked {horse} (SP {sp}) and it won."
    if learning_class == "MODEL_MISS":
        return f"{model} picked {horse} (SP {sp}) and it did not win."
    return f"{model}: {learning_class}"


def build_events(date: str) -> tuple[list[dict], dict]:
    scorecard_rows = _preflight(date)
    commit_sha = _get_commit_sha()
    events: list[dict] = []
    admitted_rows = [row for row in scorecard_rows if governed_performance_row(row)]
    for row in admitted_rows:
        source_scorecard_id = row.get("id")
        if source_scorecard_id is None:
            raise ValueError("canonical event missing stable source_scorecard_id")
        learning_class = row.get("learning_class") or "UNKNOWN"
        event_type = EVENT_TYPE_MAP.get(learning_class, "UNCLASSIFIED")
        promotion_eligible = False  # every event on every date is gated in this mission
        block_reason = "POLICY_NO_EDGE_AND_SINGLE_DAY_EVIDENCE" if (
            row.get("race_id") == "922118" and row.get("horse") == "Little Lady Rock"
            and row.get("model_name") in ("NEW_BUILD_LANE_A_MODEL", "NEW_BUILD_LANE_B_MODEL")
        ) else "PROMOTION_GATED_BY_STANDING_HARD_LAW"
        events.append({
            "run_date": row.get("run_date") or date,
            "race_id": row.get("race_id"),
            "model_name": row.get("model_name"),
            "lane_name": row.get("lane_name"),
            "horse": row.get("horse"),
            "horse_id": row.get("horse_id"),
            "source_scorecard_id": source_scorecard_id,
            "event_identity_key": f"{row.get('run_date') or date}:{source_scorecard_id}",
            "source_field": row.get("source_field"),
            "rank": row.get("rank"),
            "score": row.get("score"),
            "sp_dec": row.get("sp_dec"),
            "captured_odds_dec": row.get("captured_odds_dec"),
            "odds_capture_ts": row.get("odds_capture_ts"),
            "price_source": row.get("price_source"),
            "settled_sp_dec": row.get("settled_sp_dec"),
            "bsp_dec": row.get("bsp_dec"),
            "odds_timestamp_before_off": row.get("odds_timestamp_before_off"),
            "result_position": row.get("result_position"),
            "win": row.get("win"),
            "frame": row.get("frame"),
            "subject_outcome_code": row.get("subject_outcome_code"),
            "subject_outcome_status": row.get("subject_outcome_status") or "UNKNOWN",
            "subject_is_non_runner": bool(row.get("subject_is_non_runner")),
            "settlement_status": row.get("settlement_status") or "UNSETTLED",
            "stake_void": bool(row.get("stake_void")),
            "result_source_hash": row.get("result_source_hash"),
            "result_source_complete": bool(row.get("result_source_complete")),
            "official_evaluation_eligible": bool(row.get("official_evaluation_eligible")),
            "dashboard_metrics_eligible": bool(row.get("dashboard_metrics_eligible")),
            "evaluation_ineligible_reason": row.get("evaluation_ineligible_reason"),
            "truth_contract_version": row.get("truth_contract_version") or "CANONICAL_TRUTH_V2",
            "policy_decision": row.get("policy_decision"),
            "stake_authorised": row.get("stake_authorised"),
            "dashboard_visible": row.get("dashboard_visible"),
            "learning_class": learning_class,
            "event_type": event_type,
            "promotion_eligible": promotion_eligible,
            "promotion_block_reason": block_reason,
            "lesson": _lesson_for(row),
            "evidence": json.dumps({
                "source_path": row.get("source_path"), "notes": row.get("notes"),
                "tie_status": row.get("tie_status"),
            }),
            "generated_from_commit": commit_sha,
        })

    audit = {
        "date": date,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_table": "public.canonical_model_scorecards",
        "scorecard_row_count": len(scorecard_rows),
        "inadmissible_rows_excluded": len(scorecard_rows) - len(admitted_rows),
        "event_count": len(events),
        "event_type_counts": dict(Counter(e["event_type"] for e in events)),
        "promotion_eligible_count": sum(1 for e in events if e["promotion_eligible"]),
        # Name any learning_class this map does not cover, instead of letting it
        # vanish into UNCLASSIFIED. Three classes hid there for weeks (37% of the
        # table) purely because nothing reported which ones they were; a new
        # model added to the scorecard builder would have done the same.
        "unmapped_learning_classes": dict(Counter(
            r.get("learning_class") for r in admitted_rows
            if r.get("learning_class") not in EVENT_TYPE_MAP
        )),
        "generated_from_commit": commit_sha,
        "target_table": "public.canonical_learning_events",
    }
    return events, audit


def _dedupe_events(events: list[dict]) -> tuple[list[dict], int]:
    """Collapse equivalent rows only. Conflicting evidence needs review."""
    unique: dict[str, dict] = {}
    for event in events:
        key = event.get("event_identity_key")
        if not key or event.get("source_scorecard_id") is None or key != f"{event.get('run_date')}:{event['source_scorecard_id']}":
            raise ValueError("canonical event missing or invalid stable event_identity_key")
        if key in unique:
            fields = _different_event_fields(unique[key], event)
            if fields:
                raise ValueError(f"CANONICAL_INPUT_MISMATCH {key}: fields={','.join(fields)}")
        else:
            unique[key] = event
    return list(unique.values()), len(events) - len(unique)


def _comparable_field(field: str, value):
    if field == "evidence" and isinstance(value, str):
        return json.loads(value)
    if field == "odds_capture_ts" and isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value


def _different_event_fields(stored: dict, incoming: dict) -> list[str]:
    # A deploy changes the writer SHA, not the settled facts. Do not replace
    # the original provenance on a replay. All other event fields must agree.
    return [
        field for field in CSV_COLUMNS if field != "generated_from_commit"
        and (field not in stored or field not in incoming
             or _comparable_field(field, stored[field]) != _comparable_field(field, incoming[field]))
    ]


def _fetch_existing_events(rows: list[dict]) -> dict[str, dict]:
    from urllib.parse import urlencode

    keys = [row["event_identity_key"] for row in rows]
    existing = {}
    for offset in range(0, len(keys), 100):
        query = urlencode({
            "select": ",".join(CSV_COLUMNS),
            "event_identity_key": "in.(" + ",".join(keys[offset:offset + 100]) + ")",
        })
        stored = _sb_get(f"/canonical_learning_events?{query}")
        if not isinstance(stored, list):
            raise ValueError("Invalid canonical event readback")
        existing.update((row["event_identity_key"], row) for row in stored)
    return existing


def _unverified_events(rows: list[dict], existing: dict[str, dict]) -> list[dict]:
    missing = []
    for row in rows:
        key = row["event_identity_key"]
        if key not in existing:
            missing.append(row)
            continue
        fields = _different_event_fields(existing[key], row)
        if fields:
            raise ValueError(f"CANONICAL_EVENT_MISMATCH {key}: fields={','.join(fields)}")
    return missing


def _persist_events(events: list[dict]) -> tuple[int, str | None, int, int]:
    """Return (inserted, error, input_duplicates, verified_replays)."""
    written = collapsed = 0
    try:
        unique, collapsed = _dedupe_events(events)
        pending = _unverified_events(unique, _fetch_existing_events(unique))
        if not pending:
            return 0, None, collapsed, len(unique)
        written, error = _sb_insert_new(pending)
        if error and not error.startswith("HTTP 409:"):
            return written, error, collapsed, 0
        # The read above and INSERT can race another worker. Only a complete,
        # equivalent readback of these exact identities can certify a replay.
        missing = _unverified_events(pending, _fetch_existing_events(pending))
        if missing:
            return written, (
                f"{error or 'CANONICAL_EVENT_READBACK_MISSING'}; "
                f"{len(missing)} unverified; first identity={missing[0]['event_identity_key']}"
            ), collapsed, 0
        return written, None, collapsed, len(unique) - written
    except (ValueError, KeyError, OSError) as exc:
        return written, str(exc), collapsed, 0


def _write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k) for k in CSV_COLUMNS})


def _write_summary(events: list[dict], audit: dict, date: str, path: Path) -> None:
    lines = [
        f"# Canonical Learning Events — {date}",
        f"Generated: {audit['generated_at']}",
        "",
        f"Source: {audit['source_table']} ({audit['scorecard_row_count']} rows)",
        f"Events: {audit['event_count']}",
        "",
        "## Event type counts",
    ]
    for k, v in audit["event_type_counts"].items():
        lines.append(f"- {k}: {v}")
    lines += ["", f"Promotion-eligible events: {audit['promotion_eligible_count']} (must be 0)", "", "## Value-discovery events (policy-blocked hits)"]
    for e in events:
        if e["event_type"] == "VALUE_DISCOVERY_POLICY_BLOCKED":
            lines.append(f"- {e['model_name']} rank {e['rank']}: {e['horse']} (SP {e['sp_dec']}) race {e['race_id']} -- {e['lesson']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build canonical learning events from canonical_model_scorecards (read-only source).")
    parser.add_argument("--date", required=True)
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--delete-and-rebuild", action="store_true",
                        help="Delete existing canonical_learning_events rows for the date before inserting. "
                             "Requires --execute. Use for backfill after scorecard data was corrected.")
    args = parser.parse_args()
    execute = args.execute
    if args.date in HELD_EOD_DATES:
        raise SystemExit(f"EOD_REPLAY_HELD:{args.date}")
    delete_and_rebuild = args.delete_and_rebuild

    events, audit = build_events(args.date)
    tag = args.date.replace("-", "_")
    out_dir = ROOT / "data" / "reports"
    csv_path = out_dir / f"canonical_learning_events_{tag}.csv"
    summary_path = out_dir / f"canonical_learning_events_{tag}_summary.md"
    audit_path = out_dir / f"canonical_learning_events_{tag}_audit.json"

    _write_csv(events, csv_path)
    _write_summary(events, audit, args.date, summary_path)

    audit["mode"] = "EXECUTE" if execute else "DRY_RUN"
    audit["rows_written"] = 0
    audit["rows_verified_replay"] = 0
    audit["write_error"] = None

    print(f"Scorecard rows read: {audit['scorecard_row_count']}")
    print(f"Evidence excluded: {audit['inadmissible_rows_excluded']} (no verified pre-off settled prediction)")
    print(f"Events generated: {audit['event_count']}")
    print("Event type counts:", audit["event_type_counts"])
    print(f"Promotion-eligible events: {audit['promotion_eligible_count']} (must be 0)")

    if execute:
        unmapped = audit.get("unmapped_learning_classes", {})
        if unmapped:
            raise SystemExit(
                f"BLOCKED: {sum(unmapped.values())} rows would write as UNCLASSIFIED. "
                f"Add to EVENT_TYPE_MAP first: {sorted(str(k) for k in unmapped)}"
            )
        if delete_and_rebuild:
            deleted_count, delete_error = _sb_delete_by_date(args.date)
            if delete_error:
                raise SystemExit(f"DELETE FAILED: {delete_error}")
            print(f"DELETED {deleted_count} existing canonical_learning_events rows for {args.date}")
            audit["delete_and_rebuild_deleted"] = deleted_count
        written, error, collapsed, replayed = _persist_events(events)
        audit["duplicate_conflict_keys_collapsed"] = collapsed
        audit["rows_written"] = written
        audit["rows_verified_replay"] = replayed
        audit["write_error"] = error
        if error:
            print(f"WRITE FAILED: {error}")
        else:
            print(f"INSERTED {written}; VERIFIED REPLAY {replayed} canonical learning events")
    else:
        if audit.get("unmapped_learning_classes"):
            print(f"WARNING (dry-run): these learning_class values are not in EVENT_TYPE_MAP and would block --execute: {list(audit['unmapped_learning_classes'])}")
        print("DRY RUN — no Supabase write performed. Pass --execute to write.")

    audit_path.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(f"csv={csv_path}")
    print(f"summary={summary_path}")
    print(f"audit={audit_path}")
    if audit["write_error"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
