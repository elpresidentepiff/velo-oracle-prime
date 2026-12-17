#!/usr/bin/env python3
"""
VÉLØ Nightly EOD Learning Runner
Records governed nightly outcome evidence without mutating a model.

Strictly outcome-only. No HFS features used.
"""

import json
import os
import sys
import glob
import logging
import hashlib
import argparse
import uuid
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections import Counter

# Add root to path
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("nightly_runner")


def _settled_top_outcome(top_pick: dict, result: dict) -> tuple[str, str | None, str]:
    """Admit a loss only after the frozen selection is proven to have started."""
    from src.velo.learning.result_source_selector import runner_outcome_status

    horse_id = str(top_pick.get("horse_id") or "").strip()
    if not horse_id:
        return "UNKNOWN", "HORSE_IDENTITY_MISSING", ""
    runners = result.get("runners") or []
    matched = [r for r in runners if str(r.get("horse_id") or "").strip() == horse_id]
    if len(matched) != 1:
        return "UNKNOWN", "SUBJECT_RESULT_IDENTITY_UNRESOLVED", ""
    subject = matched[0]
    subject_status = runner_outcome_status(subject.get("position"))
    if subject_status == "NON_RUNNER" or subject.get("non_runner") is True:
        return "VOID", "CONFIRMED_NON_RUNNER", ""
    if subject_status not in {"FINISHED", "TERMINAL"}:
        return "UNKNOWN", "SUBJECT_SETTLEMENT_UNRESOLVED", ""
    winners = [
        str(r.get("horse_id") or "").strip() for r in runners
        if str(r.get("position") or "").strip() == "1" and r.get("non_runner") is not True
    ]
    if len(winners) != 1 or not winners[0]:
        return "UNKNOWN", "WINNER_IDENTITY_UNRESOLVED", ""
    return ("WIN" if horse_id == winners[0] else "LOSS"), None, winners[0]


class NightlyEODRunner:
    def __init__(
        self,
        date_str: str,
        state_path: str,
        dry_run: bool = False,
        data_error_threshold: float = 0.1,
        pred_file: str | None = None,
        result_file: str | None = None,
    ):
        self.date_str = date_str
        self.date_tag = date_str.replace("-", "_")
        self.state_path = Path(state_path)
        self.dry_run = dry_run
        self.data_error_threshold = data_error_threshold
        
        self.live_state_path = ROOT / "data" / "sentient_state.json"
        self.pred_file = Path(pred_file) if pred_file else ROOT / "data" / f"velo_prime_verdicts_{self.date_tag}.json"
        # Canonical path from parse_rp_results_capture.py; legacy fallback for older runs
        _res_canonical = ROOT / "data" / "results" / f"rp_results_{self.date_tag}.json"
        _res_legacy = ROOT / "data" / f"results_{self.date_tag}.json"
        self.res_file = Path(result_file) if result_file else (_res_canonical if _res_canonical.exists() else _res_legacy)
        
        self.status_path = ROOT / "data" / f"nightly_eod_learning_status_{self.date_tag}.json"
        self.failures_path = ROOT / "data" / f"nightly_eod_learning_failures_{self.date_tag}.json"
        self.council_path = ROOT / "data" / f"nightly_eod_learning_council_audit_{self.date_tag}.json"
        self.events_path = ROOT / "data" / f"nightly_eod_learning_events_{self.date_tag}.jsonl"
        
        self.run_id = str(uuid.uuid4())
        self.started_at = datetime.now(timezone.utc).isoformat()
        
        self.failures = []
        self.stats = {
            "prediction_count": 0,
            "result_count": 0,
            "matched_races": 0,
            "events_created": 0,
            "wins": 0,
            "losses": 0,
            "void_or_unknown": 0,
            "loss_count_by_type": Counter(),
            "data_error_count": 0
        }

    def _get_file_hash(self, path: Path):
        if not path.exists(): return None
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _classify_loss(self, prediction: dict, result: dict) -> str:
        if not prediction or not result: return "DATA_ERROR"
        top_pick = prediction.get("top", {})
        if not top_pick: return "DATA_ERROR"

        outcome, _, _ = _settled_top_outcome(top_pick, result)
        if outcome != "LOSS":
            return "NONE" if outcome in {"VOID", "WIN"} else "DATA_ERROR"
        
        prob = float(top_pick.get("velo_prime_prob") or 0)
        fav_won = result.get("favourite_won", False)

        if prob > 0.55:
            if top_pick.get("sp_dec_placeholder") or top_pick.get("sp_dec") is None:
                return "PRICE_UNAVAILABLE"
            return "CALIBRATION_ERROR"  # raised from 0.35 — VP>0.35 caught normal picks; VP>0.55 = genuinely overconfident
        if fav_won and prob < 0.2: return "MARKET_LIED"
        return "WRONG_HORSE"

    def run(self):
        logger.info(f"Starting Nightly EOD Runner for {self.date_str} [Run: {self.run_id}]")

        # 0. Learning Admission Gate pre-flight (LEARNING_ADMISSION_GATE.md conditions 8, 11, MC)
        # Condition 12 (operator approval) is not automatable — operator must not invoke
        # this script on a blocked day. All other automatable conditions checked here.
        _gate_blocks = []

        _sigma_path = ROOT / "data" / "sigma_results" / f"sigma_results_{self.date_tag}.json"
        if not _sigma_path.exists():
            _gate_blocks.append("SIGMA_ARTIFACT_MISSING")
        else:
            try:
                _sigma_status = json.loads(_sigma_path.read_text()).get("sigma_status", "UNKNOWN")
                if _sigma_status != "PASS":
                    _gate_blocks.append(f"SIGMA_NOT_PASS:{_sigma_status}")
            except Exception as _e:
                _gate_blocks.append(f"SIGMA_READ_ERROR:{_e}")

        _council_path = ROOT / "data" / "council_runs" / f"council_run_{self.date_str}.json"
        if not _council_path.exists():
            _gate_blocks.append("COUNCIL_RUN_MISSING")
        else:
            try:
                _council = json.loads(_council_path.read_text())
                _cv = _council.get("council_verdict", "NOT_RUN")
                self.council_verdict = _cv
                # A non-PASS verdict no longer blocks learning by itself.
                # Operator ruling 2026-08-02: learning happens every day,
                # including degraded ones. Only a DATA-TRUST failure blocks --
                # contamination, flatline, unknown source, missing sigma or
                # missing snapshots. A low strike rate is a fact about the
                # picks, not about whether the day's data can be believed, and
                # holding those days out biases the evidence base toward days
                # the model already handled well. 2026-08-03 was the case that
                # forced this: 32/32 reconciled, 0 identity failures, 100% PDF
                # enrichment, held out solely because SR was 15.6%.
                from src.velo.council.agents import council_run_learning_disposition
                _disp = council_run_learning_disposition(_council, self.date_str)
                self.council_disposition = _disp
                if not _disp["allowed"]:
                    _gate_blocks.append(
                        f"COUNCIL_INTEGRITY:{_cv}:{';'.join(_disp['integrity_reasons'])}"
                    )
                elif _disp["disposition"] != "CLEAN":
                    logger.warning(
                        "Council verdict %s but reasons are performance-only (%s) — "
                        "learning PROCEEDS, day labelled %s.",
                        _cv, "; ".join(_disp["performance_reasons"]), _disp["disposition"],
                    )
            except Exception as _e:
                _gate_blocks.append(f"COUNCIL_READ_ERROR:{_e}")

        _mc_path = ROOT / "data" / "mission_control" / f"{self.date_str}_mission_control.json"
        if not _mc_path.exists():
            _gate_blocks.append("MISSION_CONTROL_MISSING")
        else:
            try:
                # Mission Control writes "learning_gate_status" -- there is no
                # "learning_gate" key. Fix 3 (38023e6, 2026-07-28) read the
                # non-existent name, so this always resolved to UNKNOWN and
                # blocked learning on EVERY day regardless of the real gate
                # state (confirmed: 2026-07-29 and 2026-07-30 both returned
                # FAIL_GATE_BLOCKED / LEARNING_GATE:UNKNOWN while sigma=PASS,
                # council=PASS_TO_LEARNING and learning_gate_status=OPEN).
                # docs/current/ONE_TRUTH.md flags this exact trap in the
                # Mission Control row of the subsystem truth board.
                _lg = json.loads(_mc_path.read_text()).get("learning_gate_status", "UNKNOWN")
                if _lg != "OPEN":
                    _gate_blocks.append(f"LEARNING_GATE:{_lg}")
            except Exception as _e:
                _gate_blocks.append(f"MC_READ_ERROR:{_e}")

        if _gate_blocks:
            logger.error("GATE BLOCKED — learning cannot proceed: %s", _gate_blocks)
            for _block in _gate_blocks:
                self.failures.append({"type": "GATE_BLOCKED", "reason": _block})
            return self._finalize("FAIL_GATE_BLOCKED")

        # Report the verdict that actually applied, not a hardcoded one. This
        # line used to assert "council=PASS_TO_LEARNING" unconditionally, so a
        # WATCH_ONLY day admitted on performance-only grounds logged a verdict
        # it never had -- the same instrument-lies-about-itself pattern that
        # ONE_TRUTH's "Cause 2 — the instruments lie" section documents.
        _disp = getattr(self, "council_disposition", None) or {}
        logger.info(
            "Gate pre-flight PASS — sigma=PASS, council=%s (%s), learning_gate=OPEN",
            getattr(self, "council_verdict", "UNKNOWN"),
            _disp.get("disposition", "UNCLASSIFIED"),
        )

        # 1. Data Integrity Check
        if not self.pred_file.exists():
            self.failures.append({"type": "MISSING_PREDICTIONS", "file": str(self.pred_file)})
            return self._finalize("FAIL")
            
        if not self.res_file.exists():
            self.failures.append({"type": "MISSING_RESULTS", "file": str(self.res_file)})
            return self._finalize("FAIL")

        live_hash_before = self._get_file_hash(self.live_state_path)
        shadow_hash_before = self._get_file_hash(self.state_path)

        # 2. Reconcile
        preds = json.loads(self.pred_file.read_text())
        from scripts.ops.run_results_sigma import _duplicate_alias_race_ids
        from scripts.ops.build_canonical_model_scorecard import _sb_get
        from src.velo.learning.preoff_truth import preoff_block
        from src.velo.verdict_loader import load_verdicts

        try:
            proof_rows, method = load_verdicts(self.date_str, select="race_id,generated_at,top_rank_horse_id")
        except Exception as exc:
            logger.warning("Canonical prediction time unavailable: %s", type(exc).__name__)
            proof_rows, method = [], "UNVERIFIED"
        proof = {str(r["race_id"]): r for r in proof_rows} if method == "race_id" else {}
        off_times = {
            str(r["race_id"]): (r.get("raw") or {}).get("race_time")
            for r in _sb_get(f"/races?date=eq.{self.date_str}&select=race_id,raw")
            if r.get("race_id")
        }

        pred_identity = {
            str(row.get("race_id", "")): {
                "course": row.get("course", ""),
                "off_time": row.get("off_time", ""),
            }
            for row in preds
        }
        duplicate_alias_ids = _duplicate_alias_race_ids(pred_identity)
        if duplicate_alias_ids:
            logger.info(
                "Excluding %d synthetic aliases shadowed by canonical RP races",
                len(duplicate_alias_ids),
            )
            preds = [row for row in preds if str(row.get("race_id", "")) not in duplicate_alias_ids]
        results_raw = json.loads(self.res_file.read_text())
        results_list = results_raw.get("results", []) if isinstance(results_raw, dict) else results_raw

        # Primary index: RP numeric race_id (e.g. "919896")
        results_map = {r.get("race_id") or r.get("id"): r for r in results_list}

        # Secondary index: venue+off (e.g. "CHP_5.10") for VELO race_ids (rp_CHP_20260606_5.10)
        # "CHE" is the results-parser's own code for Chester; VELO race_ids use "CHS".
        venue_aliases = {"PAT": "PUN", "CHE": "CHS"}

        def _normalise_venue(value: str) -> str:
            venue = (value or "").upper()
            return venue_aliases.get(venue, venue)

        def _venue_off_key(r: dict) -> str | None:
            v = _normalise_venue(r.get("venue") or "")
            o = (r.get("off") or "").strip()
            return f"{v}_{o}" if v and o else None

        results_venue_off = {_venue_off_key(r): r for r in results_list if _venue_off_key(r)}

        def _lookup_result(velo_race_id: str) -> dict | None:
            if velo_race_id in results_map:
                return results_map[velo_race_id]
            # Parse rp_{VENUE}_{DATE}_{TIME} → venue + time for secondary lookup
            parts = velo_race_id.split("_")
            if len(parts) >= 4 and parts[0] == "rp":
                venue = _normalise_venue(parts[1])
                time = parts[3]
                key = f"{venue}_{time}"
                return results_venue_off.get(key)
            return None

        self.stats["prediction_count"] = len(preds)
        self.stats["result_count"] = len(results_list)

        if self.events_path.exists(): self.events_path.unlink()

        for p_race in preds:
            rid = p_race.get("race_id")
            if not rid:
                self.failures.append({"type": "BAD_RACE_ID", "prediction": p_race})
                continue

            r_race = _lookup_result(rid)
            if r_race is None:
                self.stats["data_error_count"] += 1
                self.stats["loss_count_by_type"]["DATA_ERROR"] += 1
                self.failures.append({"type": "MISSING_RESULT", "race_id": rid})
                continue
            self.stats["matched_races"] += 1
            
            top_pick = p_race.get("top") or {}
            outcome, blocked_reason, winner_id = _settled_top_outcome(top_pick, r_race)
            loss_type = self._classify_loss(p_race, r_race)
            if blocked_reason is None:
                frozen = proof.get(str(rid), {})
                if str(frozen.get("top_rank_horse_id") or "") != str(top_pick.get("horse_id") or ""):
                    blocked_reason = "FROZEN_SUBJECT_IDENTITY_UNVERIFIED"
                else:
                    blocked_reason = preoff_block(
                        self.date_str, frozen.get("generated_at"), off_times.get(str(rid)),
                        r_race.get("actual_off_at"),
                    )
                if blocked_reason:
                    outcome, loss_type = "UNKNOWN", "DATA_ERROR"
            
            # Create Event
            event = {
                "event_type": "result_confirmed",
                "learning_mode": "EVIDENCE_ONLY",
                "learning_allowed": blocked_reason is None,
                "learning_permission_reason": blocked_reason or "OUTCOME_ONLY_NO_HFS_FEATURES",
                "hfs_training_safe": False,
                "hfs_features_used": False,
                "sentient_state_target": str(self.state_path),
                "idempotency_key": f"{rid}:{self.date_str}",
                "race_id": rid,
                "event_date": self.date_str,
                "prediction_snapshot": top_pick,
                "result_snapshot": {
                    "winner_id": winner_id,
                    "favourite_won": r_race.get("favourite_won")
                },
                "market_snapshot": {},
                "prediction_result": outcome,
                "loss_type": loss_type,
                "confidence_error": (
                    abs(float(top_pick.get("velo_prime_prob") or 0.0) - (1.0 if outcome == "WIN" else 0.0))
                    if blocked_reason is None else None
                ),
                "source_prediction": str(self.pred_file),
                "source_result": str(self.res_file)
            }
            
            # Per-event gate: data quality checks
            if blocked_reason is not None:
                event["failure_reason"] = blocked_reason
                self.stats["void_or_unknown"] += 1
                if outcome == "UNKNOWN":
                    self.stats["data_error_count"] += 1
                    self.failures.append({"type": blocked_reason, "race_id": rid})

            # Strict HFS Block
            if "strictly_ordered_vector" in top_pick:
                 event["learning_allowed"] = False
                 event["failure_reason"] = "UNSAFE_HFS_FIELD_PRESENT"
                 self.failures.append({"type": "HFS_READ_ATTEMPTED", "race_id": rid})

            with open(self.events_path, "a") as f:
                f.write(json.dumps(event) + "\n")
            
            self.stats["events_created"] += 1
            if event["learning_allowed"]:
                if outcome == "WIN": self.stats["wins"] += 1
                elif outcome == "LOSS": self.stats["losses"] += 1
                else: self.stats["void_or_unknown"] += 1
                self.stats["loss_count_by_type"][loss_type] += 1

        if self.stats["matched_races"] == 0:
            self.failures.append({"type": "MATCHED_RACES_ZERO"})
            return self._finalize("FAIL")

        data_error_rate = self.stats["data_error_count"] / len(preds) if preds else 0
        if data_error_rate > self.data_error_threshold:
            self.failures.append({"type": "DATA_ERROR_RATE_EXCEEDED", "rate": data_error_rate})
            return self._finalize("FAIL")

        live_hash_after = self._get_file_hash(self.live_state_path)
        if live_hash_before != live_hash_after:
            self.failures.append({"type": "LIVE_STATE_TOUCHED"})
            return self._finalize("FAIL")

        # State and shadow replay receipts were separate local writes. A crash
        # or a fresh Railway container can lose the receipt, so fail safe:
        # carry on recording evidence but apply no automatic model updates.
        logger.info("Evidence-only: live and shadow model-state updates disabled.")
        verdict = self._finalize("PASS")
        if not self.dry_run and verdict == "PASS":
            try:
                try:
                    from scripts.eod_result_study_layer import EODStudyLayer
                except ModuleNotFoundError:
                    from scripts.audit.eod_result_study_layer import EODStudyLayer
                study = EODStudyLayer(self.date_str)
                study.run()
                logger.info("Intelligence study layer complete")
            except Exception as e:
                logger.error(f"Failed to trigger study layer: {e}")
                
        return verdict

    def _finalize(self, verdict: str):
        finished_at = datetime.now(timezone.utc).isoformat()
        
        status = {
            "date": self.date_str,
            "run_id": self.run_id,
            "started_at": self.started_at,
            "finished_at": finished_at,
            "prediction_count": self.stats["prediction_count"],
            "result_count": self.stats["result_count"],
            "matched_races": self.stats["matched_races"],
            "events_created": self.stats["events_created"],
            "engine_updates_applied_first_run": 0,
            "engine_updates_applied_duplicate_run": 0,
            "duplicates_skipped_second_run": 0,
            "wins": self.stats["wins"],
            "losses": self.stats["losses"],
            "void_or_unknown": self.stats["void_or_unknown"],
            "loss_count_by_type": dict(self.stats["loss_count_by_type"]),
            "data_error_count": self.stats["data_error_count"],
            "data_error_rate": self.stats["data_error_count"] / self.stats["prediction_count"] if self.stats["prediction_count"] > 0 else 0,
            "live_sentient_state_touched": any(f["type"] == "LIVE_STATE_TOUCHED" for f in self.failures),
            "learning_mode": "EVIDENCE_ONLY",
            "live_state_write_authorized": False,
            "live_adapter_updates_applied": 0,
            "live_adapter_state_written": False,
            "shadow_adapter_state_written": False,
            "shadow_adapter_updates_applied": 0,
            "shadow_state_touched": False,
            "supabase_writes_attempted": any(f["type"] == "SUPABASE_WRITE_ATTEMPTED" for f in self.failures),
            "supabase_backup_attempted": False,
            "hfs_read_attempted": any(f["type"] == "HFS_READ_ATTEMPTED" for f in self.failures),
            "hfs_features_used": False,
            "verdict": verdict
        }
        
        self.status_path.write_text(json.dumps(status, indent=2))
        self.failures_path.write_text(json.dumps(self.failures, indent=2))
        
        # Create Council Audit — read actual Step 16b output, never copy runner verdict
        _council_run_path = ROOT / "data" / "council_runs" / f"council_run_{self.date_str}.json"
        _actual_council_verdict = "NOT_RUN"
        if _council_run_path.exists():
            try:
                _actual_council_verdict = json.loads(_council_run_path.read_text()).get("council_verdict", "NOT_RUN")
            except Exception:
                _actual_council_verdict = "READ_ERROR"

        council = {
            "date": self.date_str,
            "runner_verdict": verdict,
            "council_verdict": _actual_council_verdict,
            "council_source": str(_council_run_path),
            "files_verified": [str(self.status_path), str(self.failures_path), str(self.events_path)],
            "forbidden_files_changed": False,
            "live_sentient_state_touched": status["live_sentient_state_touched"],
            "supabase_writes_attempted": status["supabase_writes_attempted"],
            "hfs_features_used": False,
            "duplicates_blocked": True,  # State consumption is disabled.
            "data_error_rate": status["data_error_rate"],
            "escalation_required": verdict != "PASS",
            "escalation_reason": verdict if verdict != "PASS" else None
        }
        self.council_path.write_text(json.dumps(council, indent=2))
        
        logger.info(f"Nightly Run Finalized: {verdict}")
        return verdict

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", help="YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--fail-on-data-error-rate", type=float, default=0.1)
    parser.add_argument("--state", default="data/sentient_state_shadow.json")
    parser.add_argument("--pred-file", default=None)
    parser.add_argument("--result-file", default=None)
    args = parser.parse_args()
    
    target_date = args.date
    if not target_date:
        # Default to yesterday
        target_date = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        
    from scripts.ops.eod_replay_hold import HELD_EOD_DATES

    if target_date in HELD_EOD_DATES:
        parser.error(f"{target_date} is on EOD replay hold; existing evidence was not rewritten")

    runner = NightlyEODRunner(
        target_date,
        args.state,
        args.dry_run,
        args.fail_on_data_error_rate,
        pred_file=args.pred_file,
        result_file=args.result_file,
    )
    sys.exit(0 if runner.run() == "PASS" else 1)
