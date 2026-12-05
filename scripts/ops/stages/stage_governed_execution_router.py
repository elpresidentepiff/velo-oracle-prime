"""
S23 — Governed execution router (per-race, called inside the scoring loop).
Mutates `top` in place with routing fields and signal stack.
Appends PDF plot conviction reason to `reasons` if present.
"""


def run_governed_execution_router(
    race: dict,
    top: dict,
    preds: list,
    tier: str,
    sec_prob: float,
    racecard_source: str,
    runner_map: dict,
    router,
    reasons: list,
) -> None:
    from app.services.sqpe_v17_service import _parse_class
    from src.velo.signal_stack import build_signal_stack_payload as _build_signal_stack

    top_raw_runner = runner_map.get(top.get("horse", ""), {})
    pdf_intel = top_raw_runner.get("pdf_intel", {})

    # ── v2 context fields for D/X intelligence layer ─────────────────────────
    race_name = race.get("race_name") or ""
    is_handicap = "handicap" in race_name.lower() or "hcap" in race_name.lower()
    sp_vals = [float(p.get("sp_dec") or 0) for p in preds if p.get("sp_dec")]
    fav_sp = min((v for v in sp_vals if v > 0), default=0.0)

    route_data = {
        "decision_tier": tier,
        "confidence_level": top.get("confidence_level"),
        "actual_winner_sp": top.get("sp_dec", 0.0),
        "prob_gap": float(top.get("velo_prime_prob", 0)) - sec_prob,
        "track": race.get("course"),
        "top_horse_draw": top.get("draw"),
        "market_deception_score": top.get("market_deception_score", 0),
        "plot_conviction": pdf_intel.get("plot_conviction"),
        "or_compression_score": pdf_intel.get("or_compression_score"),
        "is_postdata_pick": pdf_intel.get("is_postdata_pick"),
        "is_topspeed_pick": pdf_intel.get("is_topspeed_pick"),
        "field_size": race.get("scored") or len(preds),
        "race_type": race.get("type", "?"),
        "going": race.get("going", "?"),
        "is_handicap": is_handicap,
        "fav_sp": fav_sp,
        "velo_prime_prob": float(top.get("velo_prime_prob", 0)),
        "archetype": top.get("race_archetype", "?"),
    }
    governance = router.route_verdict(route_data)

    top["assigned_product"] = governance["assigned_product"]
    top["router_reasons"] = governance["router_reasons"]
    top["execution_allowed"] = governance["execution_allowed"]
    top["legacy_execution_allowed"] = governance.get("legacy_execution_allowed", governance["execution_allowed"])

    # ── Candidate Execution Router v1 (shadow) ───────────────────────────────
    _class_num = _parse_class(race.get("race_class") or race.get("class"))
    candidate_data = {
        "velo_prime_prob":       float(top.get("velo_prime_prob", 0)),
        "field_size":            race.get("scored") or len(preds),
        "archetype":             top.get("race_archetype", ""),
        "going":                 race.get("going", ""),
        "macro_chaos_mode":      top.get("macro_chaos_mode", False),
        "class_num":             _class_num,
        "sp_decimal":            float(top.get("sp_dec") or 0),
        "archetype_suppression": top.get("archetype_suppression", False),
    }
    candidate = router.candidate_route(candidate_data)
    top["candidate_execution_allowed"] = candidate["candidate_execution_allowed"]
    top["candidate_execution_reason"]  = candidate["candidate_execution_reason"]
    top["candidate_execution_lane"]    = candidate["candidate_execution_lane"]

    # ── Signal Stack payload (Issue #84) ─────────────────────────────────────
    top["signal_stack"] = _build_signal_stack(
        race=race,
        top=top,
        tier=tier,
        sec_prob=sec_prob,
        racecard_source=racecard_source,
        route_data=route_data,
    )

    if pdf_intel.get("plot_conviction"):
        reasons.append(f"PDF_PLOT_CONVICTION:{pdf_intel['plot_conviction']:.2f}")
