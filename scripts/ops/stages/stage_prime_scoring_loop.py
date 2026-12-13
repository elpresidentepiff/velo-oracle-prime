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
from src.velo.product_router import ProductRouter
from src.intelligence.nds import NDS as _NDS
from app.services.rich_context_history_provider import (
    CanonicalHistoryProvider,
    SupabaseHistoricalRunRepository,
)
from src.velo.rich_context_challenger import (
    assert_prime_invariant as _assert_rich_context_prime_invariant,
    build_runner_shadow_packet as _build_rich_context_packet,
)
from src.velo.horse_journey_shadow import build_horse_journey_shadow as _build_horse_journey_shadow
from src.velo.rich_context_challenger_scorer import (
    load_artifact as _load_rich_context_artifact,
    rank_scored_packets as _rank_rich_context_packets,
    score_packet as _score_rich_context_packet,
)
from src.velo.rich_context_passport_source import factual_passport_before_cutoff as _passport_before_cutoff
from src.velo.rich_context_comment_intelligence import (
    attach_comment_shadow_by_horse_id,
    build_race_comment_shadow_packet,
)
from workers.spotlight_parser import extract_spotlight_signals
from app.playbooks.playbook_g_sentient_loopback import SentientLoopbackEngine
from src.rpd import RPDv2Engine
from src.velo.rpdc_attach import resolve_runner_rpdc
from src.velo.midprice_hunter import evaluate_and_log as _midprice_evaluate
from src.velo.feature_audit import detect_vp_flatline as _detect_vp_flatline
from scripts.ops.stages.helpers import (
    effective_confidence,
    _apply_archetype,
    _apply_tie_v3_gate,
    synthesize_decision,
    _add_secondary_signals,
    _attach_bha_or_diff,
    _attach_bha_perf_trajectory,
    _apply_bha_or_diff_to_rpdc,
    _attach_rpdc_from_row,
    _derive_rpd_evidence,
)
from scripts.ops.stages.stage_db import _fetch_race_rpdc, _get_day_rpdc_name_map
from app.services.velo_prime_service import score_race_velo_prime
from scripts.ops.stages.stage_governed_execution_router import run_governed_execution_router
from scripts.ops.stages.stage_rich_context_preload import run_rich_context_preload
from scripts.ops.stages.stage_pdf_intel_preload import run_pdf_intel_preload

log = logging.getLogger("velo.run_prime")

def run_prime_scoring_loop(
    normalized, date_str, date_tag, racecard_source, ROOT, db,
    persistence_enabled, _timer, commit_sha, bha_or_diff_lookup, bha_perf_lookup,
):
    _rich_context_artifact = _load_rich_context_artifact()
    print(
        "  Rich Context challenger artifact: "
        + (_rich_context_artifact["metadata"].get("model_version") if _rich_context_artifact else "NONE (unfitted)")
    )

    router = ProductRouter()

    from scripts.ops.stages.stage_formfav_price_bridge import load_formfav_prices, attach_formfav_prices
    from scripts.ops.stages.stage_market_movement_features import attach_market_movement
    _formfav_prices_by_horse = load_formfav_prices(db, date_str)
    log.info("FormFav price bridge: %d horses loaded", len(_formfav_prices_by_horse))

    _rc_preload = run_rich_context_preload(normalized, db)
    _formfav_manifest_by_key = _rc_preload["formfav_manifest_by_key"]
    _passport_by_horse_id = _rc_preload["passport_by_horse_id"]
    _history_provider = _rc_preload["history_provider"]

    _sentient_state = None
    try:
        _g = SentientLoopbackEngine()
        _raw_state = _g.get_evolutionary_state()
        _source = "disk"
        if _raw_state.get("total_races_observed", 0) == 0:
            _source = "unknown"
        _sentient_state = {**_raw_state, "_source": _source}
        print(
            f"  [sentient] G state loaded — source={_source} "
            f"races_observed={_raw_state.get('total_races_observed', 0)} "
            f"aggression={_raw_state.get('appetite_state', {}).get('aggression_level', '?')}"
        )
    except Exception as _g_err:
        print(f"  [sentient] G state load failed (non-fatal, scoring unaffected): {_g_err}")
        _sentient_state = None

    _rpd_db = str(ROOT / "data" / "rpd_tags.db")
    rpd_engine = RPDv2Engine(db_path=_rpd_db)
    print(f"  RPD-C engine: ready (db={_rpd_db})")

    pdf_intel_cache = run_pdf_intel_preload(normalized, date_str, ROOT, _timer)

    scored = []
    score_errors = []
    _race_timings: list[dict] = []
    _spotlight_total = 0
    _rich_context_comment_eligible_total = 0
    _pdf_intel_attached_total = 0
    _flatlines: list[dict] = []
    _rich_context_packets: list[dict] = []
    _rich_context_scores: list[tuple[dict, dict]] = []
    for race in normalized:
        cid = f"{race.get('course')} {race.get('off_time', '?')}"

        course_code = (race.get("course_id") or race.get("course", "")[:3]).upper()
        cc = course_code[:3]
        merged_data = pdf_intel_cache.get(cc)
        if merged_data:
            race_time_api = race.get("off_time", "")
            api_time_clean = race_time_api.replace(":", ".")
            merged_horses = []
            for r_time, r_data in merged_data.get("races", {}).items():
                if api_time_clean == r_time or api_time_clean.endswith(r_time):
                    merged_horses = r_data.get("horses", [])
                    break
                try:
                    parts = api_time_clean.split(".")
                    if len(parts) == 2 and int(parts[0]) > 12:
                        hr_12 = str(int(parts[0]) - 12)
                        time_12 = f"{hr_12}.{parts[1]}"
                        if time_12 == r_time:
                            merged_horses = r_data.get("horses", [])
                            break
                except Exception:
                    import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_prime_today.py')
                    pass

            for runner in race.get("runners", []):
                attach_formfav_prices(runner, _formfav_prices_by_horse)
                # Promote FormFav best_win into best_odds_decimal when no RP price exists,
                # so the scorer uses a real market price and captured_odds_dec gets populated.
                if not (runner.get("best_odds_decimal") or 0):
                    _ff = runner.get("_formfav_prices") or {}
                    _bw = _ff.get("best_win")
                    if _bw:
                        try:
                            _bw_f = float(_bw)
                            if _bw_f > 1.0:
                                runner["best_odds_decimal"] = _bw_f
                                runner["_odds_source"] = "FORMFAV_BEST_WIN"
                                runner["_odds_captured_at"] = _ff.get("captured_at")
                        except (TypeError, ValueError):
                            pass
                attach_market_movement(runner)
                api_name = (runner.get("horse_name") or "").lower().strip()
                api_key = re.sub(r"[^a-z]", "", api_name)
                for h in merged_horses:
                    pdf_name = (h.get("horse_name") or "").lower().strip()
                    pdf_key = re.sub(r"[^a-z]", "", pdf_name)
                    if pdf_key == api_key or (len(pdf_key) > 4 and (pdf_key in api_key or api_key in pdf_key)):
                        runner["pdf_intel"] = h
                        break

        _pdf_attached_this_race = sum(1 for r in race.get("runners", ) if r.get("pdf_intel"))
        _pdf_intel_attached_total += _pdf_attached_this_race

        _comment_shadow_packet = build_race_comment_shadow_packet(
            race,
            captured_at=race.get("fetch_timestamp"),
        )
        _rich_context_comment_eligible_total += _comment_shadow_packet["eligible_runner_count"]

        _t_score_start = time.perf_counter()
        try:
            preds = score_race_velo_prime(race, sentient_state=_sentient_state)
            _t_score_vp = time.perf_counter() - _t_score_start
            if preds:
                _prime_before_rich_context = [dict(pred) for pred in preds]
                attach_comment_shadow_by_horse_id(preds, _comment_shadow_packet)

                _race_rich_context_packets: list[dict] = []
                _runner_by_id = {
                    str(item.get("horse_id") or ""): item
                    for item in race.get("runners", [])
                    if item.get("horse_id")
                }
                _off_iso = _comment_shadow_packet.get("off_time_utc")
                try:
                    _history_cutoff = datetime.fromisoformat(str(_off_iso)) if _off_iso else None
                except ValueError:
                    _history_cutoff = None
                for _pred in preds:
                    _horse_id = str(_pred.get("horse_id") or "")
                    _raw = _runner_by_id.get(_horse_id, {})
                    if _history_provider and _history_cutoff:
                        try:
                            _history = _history_provider.build(
                                horse_id=_horse_id,
                                as_of_cutoff=_history_cutoff,
                                current_course=race.get("course"),
                                current_distance_f=race.get("distance_f"),
                                current_going=race.get("going"),
                                current_race_class=race.get("race_class") or race.get("class"),
                                current_jockey_id=_raw.get("jockey_id"),
                                current_trainer_id=_raw.get("trainer_id"),
                            )
                        except Exception as _history_err:
                            _history = {
                                "eligible": False,
                                "source_row_ids": [],
                                "features": {},
                                "ineligibility_reasons": [f"HISTORY_PROVIDER_ERROR:{type(_history_err).__name__}"],
                            }
                    else:
                        _history = {
                            "eligible": False,
                            "source_row_ids": [],
                            "features": {},
                            "ineligibility_reasons": ["HISTORY_PROVIDER_UNAVAILABLE"],
                        }
                    _passport_facts = _passport_before_cutoff(
                        _passport_by_horse_id.get(_horse_id),
                        as_of_cutoff=_history_cutoff,
                    )
                    _journey_packet = _build_horse_journey_shadow(
                        race_id=str(race.get("race_id") or ""),
                        horse_id=_horse_id,
                        race_date=date_str,
                        runner=_raw,
                        historical_runs=_history.get("journey_history_rows") or [],
                        source_captured_at=_comment_shadow_packet.get("captured_at"),
                        race_off_time_utc=_comment_shadow_packet.get("off_time_utc"),
                    )
                    _packet = _build_rich_context_packet(
                        race_id=str(race.get("race_id") or ""),
                        horse_id=_horse_id,
                        race_date=date_str,
                        prime_snapshot=_pred,
                        formfav_manifest=_formfav_manifest_by_key.get(
                            (str(race.get("race_id") or ""), _horse_id)
                        ),
                        history_packet=_history,
                        comment_packet=_pred.get("rich_context_comment_shadow"),
                        connections_passport=_passport_facts,
                        market_facts={
                            "sp_dec": _pred.get("sp_dec"),
                            "is_fav": _pred.get("is_fav"),
                        },
                        horse_journey_packet=_journey_packet,
                    )
                    _pred["rich_context_shadow"] = _packet
                    _rich_context_packets.append(_packet)
                    _race_rich_context_packets.append(_packet)
                if _rich_context_artifact is not None:
                    _scored_this_race = []
                    for _rc_packet in _race_rich_context_packets:
                        try:
                            _rc_result = _score_rich_context_packet(_rc_packet, artifact=_rich_context_artifact)
                        except Exception as _rc_score_err:
                            _rc_result = None
                            log.warning(
                                "Rich Context scoring failed for race=%s horse=%s (non-fatal): %s",
                                _rc_packet.get("race_id"), _rc_packet.get("horse_id"), _rc_score_err,
                            )
                        _scored_this_race.append((_rc_packet, _rc_result))
                    _rank_rich_context_packets(_scored_this_race)
                    for _rc_packet, _rc_result in _scored_this_race:
                        if _rc_result is not None:
                            _rich_context_scores.append((_rc_packet, _rc_result))
                _assert_rich_context_prime_invariant(_prime_before_rich_context, preds)
                race_rpdc = _fetch_race_rpdc(race.get("race_id", ""))
                _rpdc_name_map = _get_day_rpdc_name_map(date_str) if not race_rpdc else None

                runner_map = {r.get("horse_name", ""): r for r in race.get("runners", [])}
                _spotlight_this_race = 0
                for pred in preds:
                    raw_runner = runner_map.get(pred.get("horse", ""), {})
                    horse_id = raw_runner.get("horse_id")
                    runner_rpdc, _runner_attach_method = resolve_runner_rpdc(
                        race_rpdc, _rpdc_name_map, horse_id, pred.get("horse", "")
                    )
                    runner_rpdc = runner_rpdc or {}

                    spot_text = raw_runner.get("spotlight", "")
                    if spot_text:
                        _spotlight_this_race += 1
                        spot_record = extract_spotlight_signals(
                            spot_text,
                            horse_name=pred.get("horse"),
                            race_id=race.get("race_id", "unknown"),
                            race_date=date_str,
                        )
                        pred["spotlight_score"] = (spot_record.get("sentiment_score",0.0) + 2.0) / 4.0

                    pred["headgear_run"] = 1 if raw_runner.get("headgear_run") == "1" else 0
                    pred["wind_surgery_run"] = 1 if raw_runner.get("wind_surgery_run") == "1" else 0

                    rpd_evidence, rpd_mkt_short, rpd_won_last = _derive_rpd_evidence(
                        raw_runner, race, runner_rpdc=runner_rpdc
                    )
                    rpd_suggestion = rpd_engine.suggest_tag(
                        pred.get("horse", ""),
                        rpd_evidence,
                        market_shortening=rpd_mkt_short,
                        won_last_time=rpd_won_last,
                    )
                    pred["rpd_tag"] = rpd_suggestion.suggested_tag.value
                    pred["rpd_confidence"] = rpd_suggestion.confidence
                    pred["rpd_evidence_codes"] = rpd_evidence
                _spotlight_total += _spotlight_this_race

                _flatline_info = _detect_vp_flatline(
                    race.get("race_id", ""),
                    preds,
                    racecard_source,
                )
                if _flatline_info:
                    _flatlines.append(_flatline_info)
                    log.warning(_flatline_info["warning"])

                try:
                    import pandas as _pd
                    _nds_engine = _NDS()
                    _runners_df = _pd.DataFrame([{
                        "sp_decimal": float(p.get("sp_dec") or 10.0),
                        "horse": p.get("horse", ""),
                        "date": date_str,
                        "course": race.get("course", ""),
                        "num": i + 1,
                    } for i, p in enumerate(preds)])
                    _hist_df = _pd.DataFrame()
                    _nds_results = _nds_engine.analyze_race(_runners_df, _hist_df)
                    _nds_by_horse = {r.horse_name: r for r in _nds_results}
                    log.info(
                        "[NDS] race=%s analyzed=%d/%d history=absent market_overround=default",
                        race.get("race_id"), len(_nds_results), len(preds),
                    )
                    if len(_nds_results) != len(preds):
                        log.warning("[NDS] incomplete runner analysis race=%s", race.get("race_id"))
                    for _p in preds:
                        _nr = _nds_by_horse.get(_p.get("horse", ""))
                        if _nr:
                            _p["nds_narrative"] = _nr.narrative_type.value
                            _p["nds_score"] = round(_nr.nds_score, 4)
                            _p["nds_disruption"] = _nr.disruption_strength.value
                            _p["nds_is_fade"] = _nr.is_fade_opportunity
                            _p["nds_overround_signal"] = round(_nr.overround_signal, 4)
                        else:
                            _p["nds_narrative"] = "none"
                            _p["nds_score"] = 0.0
                            _p["nds_disruption"] = "none"
                            _p["nds_is_fade"] = False
                            _p["nds_overround_signal"] = 0.0
                    _fade_flags = [_p.get("horse") for _p in preds if _p.get("nds_is_fade")]
                    if _fade_flags:
                        log.info("[NDS] FADE signals race=%s horses=%s", race.get("race_id"), _fade_flags)
                except Exception as _nds_err:
                    log.warning("[NDS] wire-in skipped: %s", _nds_err)
                    for _p in preds:
                        _p.setdefault("nds_narrative", "none")
                        _p.setdefault("nds_score", 0.0)
                        _p.setdefault("nds_is_fade", False)

                try:
                    import asyncio as _asyncio
                    _chain_result = _asyncio.run(
                        _run_chains(race, race.get("runners", []))
                    )
                    _pace_shape = (
                        _chain_result.get("pace", {})
                        .get("signals", {})
                        .get("race_shape", {})
                        .get("shape", "unknown")
                    )
                    _narrative_sig = (
                        _chain_result.get("narrative", {})
                        .get("signals", {})
                        .get("primary_narrative", {})
                        .get("narrative_type", "unknown")
                    )
                    _market_status = _chain_result.get("market", {}).get("status", "unknown")
                    for _p in preds:
                        _p["chain_pace_shape"] = _pace_shape
                        _p["chain_narrative"] = _narrative_sig
                        _p["chain_market_status"] = _market_status
                    log.info(
                        "[CHAINS] race=%s pace=%s narrative=%s market=%s",
                        race.get("race_id"), _pace_shape, _narrative_sig, _market_status,
                    )
                except Exception as _chain_err:
                    log.warning("[CHAINS] wire-in skipped: %s", _chain_err)
                    for _p in preds:
                        _p.setdefault("chain_pace_shape", "unavailable")
                        _p.setdefault("chain_narrative", "unavailable")
                        _p.setdefault("chain_market_status", "unavailable")

                top = preds[0]
                second = preds[1] if len(preds) > 1 else {}
                sec_prob = float(second.get("velo_prime_prob") or 0)
                tier, reasons = synthesize_decision(top, sec_prob, field_size=len(preds))
                top["confidence_level_raw"] = top.get("confidence_level")
                top["confidence_level_effective"] = effective_confidence(float(top.get("velo_prime_prob") or 0))
                top["rp_flatline_warning"] = _flatline_info.get("warning") if _flatline_info else None
                top["a_tier_weak_place_flag"] = tier == "A" and float(top.get("place_prob") or 0) < 0.75
                tier, reasons = _apply_tie_v3_gate(top, tier, reasons, preds)
                _apply_archetype(top, preds, tier, sec_prob)
                _add_secondary_signals(top, reasons)
                _top_row, _top_attach_method = resolve_runner_rpdc(
                    race_rpdc, _rpdc_name_map, top.get("horse_id"), top.get("horse")
                )
                _attach_rpdc_from_row(top, _top_row)
                top["rpdc_attach_method"] = _top_attach_method
                if _top_attach_method == "ambiguous_blocked":
                    top["rpdc_lookup_status"] = "ambiguous_blocked"
                _attach_bha_or_diff(
                    top, race.get("type") or race.get("race_type") or "", bha_or_diff_lookup
                )
                _attach_bha_perf_trajectory(
                    top, race.get("type") or race.get("race_type") or "", bha_perf_lookup
                )
                _apply_bha_or_diff_to_rpdc(top)
                _rt = (race.get("type") or race.get("race_type") or "").lower()
                if "claim" in _rt:
                    _tags = list(top.get("rpdc_tags") or [])
                    if "OWNERSHIP_CHANGE" not in _tags:
                        _tags.append("OWNERSHIP_CHANGE")
                        top["rpdc_tags"] = _tags
                        top["claiming_race"] = True
                        log.debug("OWNERSHIP_CHANGE badge added for %s (claiming race)", top.get("horse"))
                else:
                    top["claiming_race"] = False

                run_governed_execution_router(
                    race, top, preds, tier, sec_prob, racecard_source, runner_map, router, reasons
                )

                scored.append((race, preds, tier, reasons))

                try:
                    _midprice_verdict = _midprice_evaluate(
                        race_id=race.get("race_id", ""),
                        race_date=date_str,
                        course=race.get("course", ""),
                        off_time=race.get("off_time", ""),
                        tier=tier,
                        top_pick=top.get("horse", ""),
                        top_vp=top.get("velo_prime_prob"),
                        top_mds=top.get("market_deception_score"),
                        top_improvement=top.get("improvement_score"),
                        top_place_prob=top.get("place_prob"),
                        field_size=len(preds),
                        class_num=race.get("class_num") or race.get("race_class"),
                        sp_dec=top.get("sp_dec"),
                    )
                    top["midprice_shadow_action"] = _midprice_verdict.get("shadow_action")
                    top["midprice_shadow_evidence"] = _midprice_verdict.get("evidence")
                    top["midprice_shadow_field_band"] = _midprice_verdict.get("field_band")
                    top["midprice_shadow_rule_version"] = _midprice_verdict.get("rule_version")
                except Exception as _mph_exc:
                    log.warning("midprice_hunter shadow eval failed: %s", _mph_exc)

                _n_runners_this_race = len(preds)
                _per_runner_avg_ms = round(_t_score_vp / _n_runners_this_race *1000, 3) if _n_runners_this_race else 0.0
                _race_timings.append({
                    "race_id": race.get("race_id", ""),
                    "course": race.get("course", ""),
                    "off_time": race.get("off_time", ""),
                    "runners": _n_runners_this_race,
                    "score_race_velo_prime_sec": round(_t_score_vp, 4),
                    "per_runner_avg_ms": _per_runner_avg_ms,
                    "pdf_intel_attached_count": _pdf_attached_this_race,
                    "spotlight_parsed_count": _spotlight_this_race,
                })
                prob_gap_val = float(top.get("velo_prime_prob", 0)) - sec_prob
                gate_note = f" [TIE^{top.get('tie_gate_tier_upgrade', '')}]" if top.get("tie_gate_tier_upgrade") else ""
                arch_note = f" [{top.get('race_archetype', '?')}:{(top.get('archetype_confidence') or '?').upper()}]"
                print(
                    f"  SCORED  {race.get('course', '?'):22s}  {race.get('off_time', '?'):5s}"
                    f"  race_id={race.get('race_id', '?')}\n"
                    f"          horse={top['horse']:<25s}  tier={tier}  conf={top.get('confidence_level', '?')}{gate_note}{arch_note}\n"
                    f"          prob={top.get('velo_prime_prob', 0):.4f}  gap={prob_gap_val:.4f}"
                    f"  mds={top.get('market_deception_score', 0):.4f}\n"
                    f"          product={top.get('assigned_product', '?'):15s}"
                    f"  exec={top.get('execution_allowed', '?')}"
                    f"  reasons={top.get('router_reasons', '?')}"
                )
            else:
                score_errors.append((race, "no predictions returned"))
                print(f"  SKIP  {cid} — no predictions returned")
        except Exception as e:
            score_errors.append((race, str(e)))
            print(f"  FAIL  {cid} — {e}")

    print(f"\n  Scored: {len(scored)}  Errors: {len(score_errors)}")

    return {
        "scored": scored,
        "score_errors": score_errors,
        "_race_timings": _race_timings,
        "_spotlight_total": _spotlight_total,
        "_rich_context_comment_eligible_total": _rich_context_comment_eligible_total,
        "_pdf_intel_attached_total": _pdf_intel_attached_total,
        "_flatlines": _flatlines,
        "_rich_context_packets": _rich_context_packets,
        "_rich_context_scores": _rich_context_scores,
        "_rich_context_artifact": _rich_context_artifact,
        "pdf_intel_cache": pdf_intel_cache,
    }
