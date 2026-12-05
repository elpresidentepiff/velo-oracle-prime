"""MAIN-01: Step 5 Telegram output — extracted from run_prime_today.py by VELORIUM."""

import os
from collections import Counter

from scripts.ops.stages.helpers import (
    _build_place_signal_tg,
    build_governed_card,
    card_overall_label,
    render_signal_attribution_panel,
)


def run_step5_telegram(
    *,
    tg,
    pf_result,
    display_date: str,
    racecard_source: str,
    feature_degraded_banner: str,
    degraded_components: list,
    notify_enabled: bool,
    pdf_intel_cache: dict,
    scored: list,
    normalized: list,
    persist_map: dict,
    persist_ok: int,
    persist_fail: int,
    score_errors: list,
    raw_races: list,
    date_str: str,
) -> None:
    """Send all Telegram messages for the day's scoring run (Step 5)."""

    # A. Pre-flight report
    pf_lines = [f"  {c.name}: {'OK' if c.passed else c.detail}" for c in pf_result.checks]
    tg(
        f"VELO PRE-FLIGHT REPORT — {display_date}\n"
        f"repo:       elpresidentepiff/velo-oracle-prime\n"
        f"racecards:  {racecard_source}\n" + "\n".join(pf_lines) + "\n"
        f"STATUS:     {pf_result.status}"
    )
    print("  Sent: pre-flight report")

    # A0a. FEATURE_DEGRADED_BANNER — sent immediately after pre-flight if degraded
    if feature_degraded_banner and notify_enabled:
        tg(feature_degraded_banner, label="FEATURE_DEGRADED_BANNER")
        print(f"  Sent: FEATURE_DEGRADED_BANNER ({', '.join(degraded_components)})")

    # A1. CASH RUNS — scan merged PDF data for postdata PLOT candidates
    cash_runs = []
    for cc, merged_data in pdf_intel_cache.items():
        if not merged_data:
            continue
        for r_time, r_data in merged_data.get("races", {}).items():
            for h in r_data.get("horses", []):
                ps = float(h.get("postdata_score") or 0)
                tf = str(h.get("trainer_form") or "")
                ors = float(h.get("or_compression_score") or 0)
                if ps >= 0.70 and tf == "strong_positive" and ors > 0:
                    cash_runs.append({
                        "venue": cc,
                        "time": r_time,
                        "name": h.get("horse_name", "?"),
                        "postdata_score": ps,
                        "or_compression_score": ors,
                        "trainer_form": tf,
                    })

    if cash_runs:
        lines = [f"CASH RUNS — {display_date}", "=" * 34]
        for cr in cash_runs:
            lines.append(
                f"{cr['venue'].upper()} {cr['time']}  {cr['name'].upper()}\n"
                f"  postdata={cr['postdata_score']:.2f}  OR_compress={cr['or_compression_score']:.2f}"
            )
        tg("\n".join(lines))
        print(f"  Sent: CASH RUNS ({len(cash_runs)} horses)")
    else:
        print("  Cash runs: none detected from RP-merged data")

    # B. Decision Synthesis Layer — bucket scored races by tier
    buckets: dict = {"A": [], "B": [], "C": [], "D": [], "X": []}
    for race, preds, tier, reasons in scored:
        top = preds[0]
        second = preds[1] if len(preds) > 1 else {}
        buckets[tier].append((race, top, second, reasons))

    a_n = len(buckets["A"])
    b_n = len(buckets["B"])
    c_n = len(buckets["C"])
    d_n = len(buckets["D"])
    x_n = len(buckets["X"])
    overall = card_overall_label(a_n, b_n, len(scored))

    # Day posture header
    tg(
        f"VELO DAY POSTURE — {display_date}\n"
        f"{'─' * 34}\n"
        f"SOURCE:     {racecard_source}\n"
        f"A-STRIKE:   {a_n}\n"
        f"B-PLAYABLE: {b_n}\n"
        f"C-WATCH:    {c_n}\n"
        f"D-NO BET:   {d_n}\n"
        f"X-CHAOS:    {x_n}\n"
        f"Total:      {len(scored)}\n"
        f"Overall:    {overall}"
    )
    print(f"  Sent: day posture  A={a_n} B={b_n} C={c_n} D={d_n} X={x_n}  [{overall}]")

    # A-STRIKE — individual governed card per race
    for race, top, second, reasons in buckets["A"]:
        rid = race.get("race_id")
        if persist_map.get(rid):
            card = build_governed_card(race, top, second, "A", reasons, racecard_source, date_str)
            tg(card)
            print(f"  Sent: A-STRIKE (Governed) — {race.get('course')} {race.get('off_time')}")
        else:
            tg(
                f"⚠ CRITICAL: PERSISTENCE FAILURE — A-STRIKE SUPPRESSED\nCourse: {race.get('course')} {race.get('off_time')}\nSignal exists but was not written to DB. Truth loop protected."
            )
            print(f"  SUPPRESSED: A-STRIKE — {race.get('course')} — persistence failed")

    # B-PLAYABLE — individual governed card per race
    for race, top, second, reasons in buckets["B"]:
        rid = race.get("race_id")
        if persist_map.get(rid):
            card = build_governed_card(race, top, second, "B", reasons, racecard_source, date_str)
            tg(card)
            print(f"  Sent: B-PLAYABLE (Governed) — {race.get('course')} {race.get('off_time')}")
        else:
            tg(
                f"⚠ WARNING: PERSISTENCE FAILURE — B-PLAYABLE SUPPRESSED\nCourse: {race.get('course')} {race.get('off_time')}\nSignal suppressed to protect truth loop."
            )
            print(f"  SUPPRESSED: B-PLAYABLE — {race.get('course')} — persistence failed")

    # C-WATCH — grouped brief list
    if buckets["C"]:
        lines = [f"C-WATCH LIST — {display_date}", "─" * 34]
        for race, top, second, reasons in buckets["C"]:
            course = race.get("course", "?").upper()
            off = race.get("off_time", "?")
            primary = top.get("horse", "?")
            prob = float(top.get("velo_prime_prob") or 0)
            place = float(top.get("place_prob") or 0)
            gap = prob - float(second.get("velo_prime_prob") or 0)
            r0 = reasons[1] if len(reasons) > 1 else reasons[0] if reasons else ""
            panel = render_signal_attribution_panel(race, top, "C", compact=True)
            lines.append(
                f"{course} {off}  {primary}\n"
                f"  prob {prob:.3f} | gap {gap:.3f} | place {place:.3f}\n"
                f"{panel}\n"
                f"  {r0}"
            )
        tg("\n".join(lines))
        print(f"  Sent: C-WATCH list ({c_n} races)")

    # PLACE SIGNALS — gated by VELO_ENABLE_PLACE_SIGNAL_TELEGRAM=1
    if os.getenv("VELO_ENABLE_PLACE_SIGNAL_TELEGRAM", "0") == "1":
        try:
            place_msg = _build_place_signal_tg(scored, display_date)
            if place_msg:
                tg(place_msg)
                print("  Sent: PLACE SIGNALS — LIVE OPERATOR VISIBILITY")
            else:
                print("  Place signals: no active stacks (ELITE through BASE_TRUST) — nothing sent")
        except Exception as _ps_err:
            print(f"  Place signals: skipped — {_ps_err}")
    else:
        print("  Place signals: DISABLED (set VELO_ENABLE_PLACE_SIGNAL_TELEGRAM=1 to enable)")

    # D / X — summary pass list
    pass_races = buckets["D"] + buckets["X"]
    if pass_races:
        lines = [f"D/X PASS LIST — {display_date}", "─" * 34]
        for tier_tag, bucket in (("D", buckets["D"]), ("X", buckets["X"])):
            for race, top, _second, reasons in bucket:
                course = race.get("course", "?").upper()
                off = race.get("off_time", "?")
                primary = top.get("horse", "?")
                r0 = reasons[0] if reasons else tier_tag
                lines.append(f"{tier_tag} {course} {off}  {primary}  — {r0}")
        tg("\n".join(lines))
        print(f"  Sent: D/X pass list ({d_n + x_n} races)")

    # C. Persistence report
    persist_status = "PASS" if (persist_fail == 0 and len(score_errors) == 0) else "FAIL"
    tg(
        f"VELO PERSISTENCE REPORT — {display_date}\n"
        f"Races fetched:   {len(raw_races)}\n"
        f"Races scored:    {len(scored)}\n"
        f"Rows in Supabase: {persist_ok}\n"
        f"Failures:         {persist_fail}\n"
        f"Table:            velo_verdicts\n"
        f"Status:           {persist_status}"
    )
    print(f"  Sent: persistence report ({persist_status})")

    # D. Final proof report
    final_status = "PASS" if (persist_fail == 0 and len(scored) == len(normalized)) else "FAIL"
    tg(
        f"VELO FINAL REPORT — {display_date}\n"
        f"Total races:     {len(normalized)}\n"
        f"Scored by PRIME: {len(scored)}\n"
        f"Persisted:       {persist_ok}\n"
        f"Telegram:        {'YES' if notify_enabled else 'NO'}\n"
        f"Final status:    {final_status}"
    )
    print(f"  Sent: final report ({final_status})")
