"""
scripts/ops/stages/helpers.py
Pure helper functions extracted from run_prime_today.py.
No dependency on pipeline state (_timer, _stage_gates, main() locals).
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parent.parent.parent.parent
import sys
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.runtime_env import utc_now  # noqa: E402

logger = logging.getLogger(__name__)
log = logger  # alias used by extracted functions

# Module-level cache globals (populated by _load_* functions called once per run)
# Constants referenced by helper functions
TIER_LABELS = {
    "A": "A-STRIKE", "B": "B-PLAYABLE", "C": "C-WATCH", "D": "D-NO BET", "X": "X-CHAOS",
}
TIER_ACTIONS = {
    "A": "back win — primary selection",
    "B": "playable if price >= fair value — check market",
    "C": "watch price — each-way angle if generous",
    "D": "no bet — insufficient edge",
    "X": "pass — race shape unreliable",
}
SIGNAL_STACK_EVIDENCE = {
    "VP30_TIER_A": {"icon": "✅", "n": 162, "sr": 40.1, "frame": 77.2, "status": "SHADOW_CANDIDATE"},
    "MDS_HIGH": {"icon": "🔥", "n": 31, "sr": 54.8, "frame": 96.8, "status": "SHADOW_CANDIDATE"},
    "IMPROVE_HIGH": {"icon": "📈", "n": 62, "sr": 43.5, "frame": 82.3, "status": "SHADOW_CANDIDATE"},
    "PLACE_PROB_HIGH": {"icon": "🟡", "n": 392, "sr": 31.6, "frame": 66.8, "status": "WATCHLIST"},
    "B_LOW_VP_SUPPRESS": {"icon": "⚠️", "n": 272, "sr": 16.9, "frame": 44.1, "status": "SUPPRESS_CANDIDATE"},
}
SIGNAL_STACK_OPERATOR_NOTE = "SHADOW EVIDENCE ONLY — NO STAKING AUTOMATION"
VP_DRAG_NOTE = "⚠️ VP_020_030_DRAG — 18.0% SR | 47.8% frame"
MID_PRICE_NOTE = "🔬 MID_PRICE_ZONE_WATCH — SP 3.0–8.5 research zone | FORENSICS_ONLY"
SHORT_FAV_NOTE = "⚠️ SHORT_FAV_OVERRIDE_WATCH — SP<3.0 compressed market zone"

def effective_confidence(prob: float) -> str:
    """
    Recompute confidence from the final normalized velo_prime_prob.
    Must stay in sync with the boundary used in synthesize_decision().
    This is the canonical post-normalization label — use this for storage
    and display, not the raw ensemble label.
    """
    if prob >= 0.45:
        return "high"
    if prob >= 0.15:
        return "normal"
    return "low"

def _apply_archetype(
    top: dict,
    preds: list[dict],
    tier: str,
    sec_prob: float,
) -> None:
    """
    Classify race archetype and store result on top dict.

    Runs after TIE v3 gate so it can see the final tier.
    Stores archetype fields directly on top so they persist with the verdict
    and appear in build_decision_card.
    """
    try:
        from src.intelligence.race_archetypes import RaceArchetypeClassifier

        prob = float(top.get("velo_prime_prob") or 0)
        separation = prob - float(sec_prob or 0)
        archetype = RaceArchetypeClassifier().classify(top, preds, tier, separation)
        top.update(archetype.to_dict())
    except Exception as e:
        import logging

        logging.getLogger("velo.run_prime").warning("Archetype classification failed: %s", e)

def _apply_tie_v3_gate(
    top: dict,
    tier: str,
    reasons: list[str],
    preds: list[dict],
) -> tuple[str, list[str]]:
    """
    Apply TIE v3 conviction gate after synthesize_decision().

    Signal counts are pre-computed in score_race_velo_prime() where live
    doctrine features (days_since_run, sp_rank, trainer_timing_score etc.)
    are available. This function applies the policy decisions now that
    current_tier is known.

    Upgrade path : top pick tie_gate_signal_count >= MIN_SIGNALS_FOR_UPGRADE
                   AND tier in (C, D) → promote to B or C
    EW path      : any runner with signal_count >= MIN_SIGNALS_FOR_EW_FLAG
                   AND SP > LONGSHOT_SP_THRESHOLD AND not fav → annotate

    Does NOT alter velo_prime_prob or ensemble ranking.
    """
    # ── PLOT UPGRADE LOGIC ──────────────────────────────────────────────────
    pdf_intel = top.get("pdf_intel", {})
    plot_score = float(pdf_intel.get("plot_conviction", 0.0))
    or_delta = float(pdf_intel.get("or_delta_to_best_win", 0.0))

    if plot_score >= 0.85:
        if tier == "B":
            tier = "A"
            reasons.append(f"PLOT_UPGRADE:ELITE({plot_score:.2f})")
        elif tier == "C":
            tier = "B"
            reasons.append(f"PLOT_UPGRADE:STRONG({plot_score:.2f})")
    elif plot_score >= 0.70 and or_delta < 0:
        if tier == "C":
            tier = "B"
            reasons.append(f"PLOT_UPGRADE:INTENT({plot_score:.2f}|OR:{or_delta})")
    try:
        from src.intelligence.tie_v3_gate import (
            LONGSHOT_SP_THRESHOLD,
            MIN_SIGNALS_FOR_EW_FLAG,
            MIN_SIGNALS_FOR_UPGRADE,
        )

        # ── Upgrade path — top pick only ──────────────────────────────────────
        n = top.get("tie_gate_signal_count", 0)
        signals = top.get("tie_gate_signals", [])
        sp_top = float(top.get("sp_dec") or 0)
        is_fav = bool(top.get("is_fav"))

        top["tie_gate_fires"] = False
        top["tie_gate_tier_upgrade"] = None
        top["tie_gate_ew_flag"] = False

        if n >= MIN_SIGNALS_FOR_UPGRADE and tier in ("C", "D"):
            upgraded = "B" if tier == "C" else "C"
            top["tie_gate_fires"] = True
            top["tie_gate_tier_upgrade"] = upgraded
            reasons.append(f"TIE v3: {n} intent signals → upgrade {tier}→{upgraded} [{', '.join(signals)}]")
            tier = upgraded

        # ── EW path — top pick ────────────────────────────────────────────────
        if n >= MIN_SIGNALS_FOR_EW_FLAG and sp_top > LONGSHOT_SP_THRESHOLD and not is_fav:
            top["tie_gate_fires"] = True
            top["tie_gate_ew_flag"] = True
            if not top.get("tie_gate_tier_upgrade"):
                reasons.append(f"TIE v3 EW: {n} signals + SP {sp_top:.1f} → each-way angle")

        # ── EW scan — rest of field (observability only, no tier change) ──────
        for runner in preds[1:]:
            rn = runner.get("tie_gate_signal_count", 0)
            rsp = float(runner.get("sp_dec") or 0)
            rfav = bool(runner.get("is_fav"))
            runner["tie_gate_fires"] = False
            runner["tie_gate_ew_flag"] = rn >= MIN_SIGNALS_FOR_EW_FLAG and rsp > LONGSHOT_SP_THRESHOLD and not rfav
            if runner["tie_gate_ew_flag"]:
                runner["tie_gate_fires"] = True

    except Exception as e:
        import logging

        logging.getLogger("velo.run_prime").warning("TIE v3 gate policy failed: %s", e)

    return tier, reasons

def synthesize_decision(top: dict, second_prob: float, field_size: int = 0) -> tuple[str, list[str]]:
    """
    Returns (tier, reasons) where tier is A/B/C/D/X.
    Uses full available signal stack from velo_prime_v1 output.

    Parameters
    ----------
    top : dict
        Highest-ranked runner from score_race_velo_prime output.
    second_prob : float
        velo_prime_prob of the second-ranked runner (0.0 if no second runner).
    field_size : int
        Number of runners in the race (len(preds)).  Required to guard against
        single-runner races where gap == prob, making every gap threshold trivial.
    """
    prob = float(top.get("velo_prime_prob") or 0)
    place = float(top.get("place_prob") or 0)
    longshot = float(top.get("longshot_prob") or 0)
    sp_dec = float(top.get("sp_dec") or 0)
    improve = float(top.get("improvement_score") or 0)
    # macro_chaos_mode may be None (failed) or bool (known). Treat None as unknown → force chaos.
    _chaos_raw = top.get("macro_chaos_mode")
    chaos_m = bool(_chaos_raw) if _chaos_raw is not None else True
    trap = (top.get("favourite_trap_risk") or "normal").lower()
    gap = prob - second_prob

    # ── Pre-condition blockers ────────────────────────────────────────────────
    # These two checks run before any tier logic and force X-CHAOS hard.

    # 1. Single-runner race: gap == prob is mathematically guaranteed —
    #    every A/B gap threshold becomes trivially true. Model has no real signal.
    if field_size == 1:
        return "X", ["single-runner race (field_size=1) — gap is meaningless, no model signal"]

    # 2. Horse state tagging failed: doctrine signals (days_since_run, trainer timing,
    #    etc.) are absent. A/B decisions require horse state to be valid.
    if top.get("horse_state_failed"):
        return "X", ["horse state tagging failed — required signals absent, cannot evaluate tier"]

    # confidence_level is assigned pre-normalization in the ensemble, then the field
    # normalization step raises the top horse's prob without updating the label.
    # Recompute from the already-normalized prob so A/B gates see the real signal.
    eff_conf = effective_confidence(prob)

    # Longshot gate: only meaningful when horse is genuinely a longshot (SP >= 10).
    # The specialist longshot model scores all runners but was trained on SP >= 10 data.
    # Without the SP guard, short-priced favourites with high longshot_score trigger X.
    longshot_trigger = longshot > 0.35 and sp_dec >= 10.0

    reasons = []

    # ── X-CHAOS ───────────────────────────────────────────────────────────────
    # Trigger X only when model is genuinely blind: flat field, no place floor,
    # outsider dominance (longshot SP-gated), or macro chaos.
    # gap=0 alone does NOT trigger X if place >= 0.40.
    #
    # Strong-signal escape: if the horse itself shows real edge (prob ≥ 0.18,
    # place ≥ 0.35), race-shape signals (tight gap, outsider pressure) should not
    # bury it in X-CHAOS. macro_chaos_mode is market-wide — it stays a hard block.
    strong_escape = prob >= 0.18 and place >= 0.35
    if (
        prob < 0.10
        or (gap < 0.015 and place < 0.40 and not strong_escape)
        or (longshot_trigger and not strong_escape)
        or chaos_m
    ):
        if prob < 0.10:
            reasons.append(f"flat field — top prob {prob:.3f} below threshold")
        if gap < 0.015 and place < 0.40:
            reasons.append(f"no separation (gap {gap:.3f}) and weak place floor ({place:.3f})")
        if longshot_trigger:
            reasons.append(f"outsider pressure — longshot signal {longshot:.3f} (SP {sp_dec:.1f})")
        if chaos_m:
            reasons.append("macro chaos mode active")
        reasons.append("model cannot identify reliable leader")
        return "X", reasons

    # ── Core numbers always logged ─────────────────────────────────────────────
    reasons.append(f"win {prob:.3f} | gap {gap:.3f} | place {place:.3f}")

    # ── A-STRIKE ──────────────────────────────────────────────────────────────
    if prob >= 0.32 and gap >= 0.08 and place >= 0.52 and eff_conf not in ("low",) and trap != "high":
        reasons.append(f"strong separation gap {gap:.3f}")
        reasons.append(f"place floor solid {place:.3f}")
        if improve > 0.20:
            reasons.append(f"form improvement signal {improve:.2f}")
        return "A", reasons

    # ── B-PLAYABLE ────────────────────────────────────────────────────────────
    b_place_ok = place >= 0.45
    b_gap_ok = gap >= 0.08
    b_improve = improve >= 0.18
    if prob >= 0.15 and gap >= 0.03 and eff_conf not in ("low",) and (b_place_ok or b_gap_ok or b_improve):
        if b_gap_ok:
            reasons.append(f"field separation gap {gap:.3f}")
        if b_place_ok:
            reasons.append(f"strong place floor {place:.3f}")
        if b_improve:
            reasons.append(f"form improvement signal {improve:.2f}")
        if not b_place_ok and not b_gap_ok and not b_improve:
            reasons.append("marginal signal — price dependent")
        return "B", reasons

    # ── C-WATCH ───────────────────────────────────────────────────────────────
    if (prob >= 0.13 and gap >= 0.02) or (place >= 0.55 and prob >= 0.11):
        if place >= 0.55:
            reasons.append(f"place floor {place:.3f} — each-way angle possible")
        if prob >= 0.13 and gap >= 0.02:
            reasons.append("some win signal but not enough separation")
        return "C", reasons

    # ── D-NO BET ──────────────────────────────────────────────────────────────
    reasons.append("win signal weak — no clear betting angle")
    if place < 0.35:
        reasons.append(f"place floor also weak {place:.3f}")
    return "D", reasons

def _add_secondary_signals(top: dict, reasons: list) -> None:
    """Append market/intent signals to an existing reason list (in-place)."""
    mkt_dec = top.get("market_deception_score")
    release = float(top.get("release_day_prob") or 0)
    trap = (top.get("favourite_trap_risk") or "normal").lower()
    if mkt_dec is not None:
        m = float(mkt_dec)
        if m > 0.55:
            reasons.append(f"market deception {m:.2f} — possible overlay")
        elif m < 0.15:
            reasons.append(f"market aligned {m:.2f}")
    if release > 0.40:
        reasons.append(f"trainer release signal {release:.2f}")
    if trap != "normal":
        reasons.append(f"favourite trap risk: {trap}")

def _load_bha_or_diff_lookup() -> dict[str, dict[str, int]]:
    """Load data/bha_or_diff_latest.csv into a normalised name→discipline→diff dict.

    BHA name format: 'HORSE NAME (IRE)' → normalised to 'horse name' (suffix stripped).
    Disciplines stored: flat, awt, chase, hurdle (match by race_type at lookup time).
    Returns empty dict silently if file absent — signal is optional enrichment.
    """
    import csv as _csv
    import re as _re

    _suffix_re = _re.compile(r"\s*\([A-Z]{2,4}\)\s*$")
    path = ROOT / "data" / "bha_or_diff_latest.csv"
    if not path.exists():
        log.warning("BHA OR diff file not found: %s — or_diff signal disabled", path)
        return {}

    lookup: dict[str, dict[str, int]] = {}
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            for row in _csv.DictReader(fh):
                raw_name = (row.get("Name") or "").strip()
                norm = _suffix_re.sub("", raw_name).lower().strip()
                if not norm:
                    continue
                discs: dict[str, int] = {}
                for disc, col in (("flat", "Diff Flat"), ("awt", "Diff AWT"),
                                  ("chase", "Diff Chase"), ("hurdle", "Diff Hurdle")):
                    v = (row.get(col) or "").strip()
                    if v and v != "-":
                        try:
                            discs[disc] = int(v.replace("+", ""))
                        except ValueError:
                            import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_prime_today.py')
                            pass
                if discs:
                    lookup[norm] = discs
        log.info("BHA OR diff lookup loaded: %d horses with rating changes", len(lookup))
    except Exception as exc:
        log.warning("BHA OR diff load failed: %s", exc)
    return lookup

def _attach_bha_or_diff(
    top: dict, race_type: str, bha_or_diff_lookup: dict[str, dict[str, int]]
) -> None:
    """Attach BHA official rating diff to the top pick (observability badge only).

    Looks up top['horse'] in the caller-supplied lookup by normalised name.
    Selects the discipline column matching race_type:
      Flat / flat / turf → flat diff
      AWT / aw / allweather → awt diff
      Chase / steeplechase → chase diff
      Hurdle / NHF / nhflat → hurdle diff
    Writes: bha_or_diff (int|None), bha_or_diff_flag ('RAISED'|'LOWERED'|None),
            bha_or_diff_magnitude (int|None).
    Never raises.
    """
    import re as _re

    if not bha_or_diff_lookup:
        top.setdefault("bha_or_diff", None)
        top.setdefault("bha_or_diff_flag", None)
        top.setdefault("bha_or_diff_magnitude", None)
        return

    _suffix_re = _re.compile(r"\s*\([A-Z]{2,4}\)\s*$")
    raw_name = (top.get("horse") or "").strip()
    norm = _suffix_re.sub("", raw_name).lower().strip()

    rt = (race_type or "").lower()
    if "chase" in rt or "steeplechase" in rt:
        disc = "chase"
    elif "hurdle" in rt or "nhf" in rt or "nh flat" in rt or "national hunt flat" in rt:
        disc = "hurdle"
    elif "aw" in rt or "allweather" in rt or "all-weather" in rt or "polytrack" in rt or "tapeta" in rt:
        disc = "awt"
    else:
        disc = "flat"

    horse_discs = bha_or_diff_lookup.get(norm)
    diff = None
    if horse_discs:
        diff = horse_discs.get(disc)
        # AWT races arrive as race_type='Flat'; fall back to awt diff if flat absent
        if diff is None and disc == "flat":
            diff = horse_discs.get("awt")

    top["bha_or_diff"] = diff
    top["bha_or_diff_flag"] = ("RAISED" if diff > 0 else "LOWERED") if diff is not None else None
    top["bha_or_diff_magnitude"] = abs(diff) if diff is not None else None

def _load_bha_perf_lookup() -> dict[str, list[tuple[str, int | None]]]:
    """Load data/bha_perf_figures_latest.csv into a name→[(surf,fig)...] dict.

    Figures are ordered latest-first (position 0 = most recent run).
    fig=None means 'x' (ran, no figure). Missing '-' entries are omitted.
    Returns empty dict silently if file absent.
    """
    import csv as _csv
    import re as _re

    _suffix_re = _re.compile(r"\s*\([A-Z]{2,4}\)\s*$")
    _fig_re = _re.compile(r"^([TAHSNM]):(.+)$")
    path = ROOT / "data" / "bha_perf_figures_latest.csv"
    if not path.exists():
        log.warning("BHA perf figures file not found: %s — surf_traj signal disabled", path)
        return {}

    lookup: dict[str, list[tuple[str, int | None]]] = {}
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            reader = _csv.DictReader(fh)
            cols = ["Latest", "2 runs ago", "3 runs ago", "4 runs ago", "5 runs ago", "6 runs ago"]
            for row in reader:
                raw_name = (row.get("Racehorse") or "").strip()
                norm = _suffix_re.sub("", raw_name).lower().strip()
                if not norm:
                    continue
                figs: list[tuple[str, int | None]] = []
                for col in cols:
                    cell = (row.get(col) or "").strip()
                    m = _fig_re.match(cell)
                    if not m:
                        continue  # '-' or empty — no run recorded here
                    surf, val = m.group(1), m.group(2)
                    if val == "x":
                        figs.append((surf, None))  # ran, no figure
                    else:
                        try:
                            figs.append((surf, int(val)))
                        except ValueError:
                            figs.append((surf, None))
                if figs:
                    lookup[norm] = figs
        log.info("BHA perf figures lookup loaded: %d horses", len(lookup))
    except Exception as exc:
        log.warning("BHA perf figures load failed: %s", exc)
    return lookup

def _surf_traj_slope(values: list[int]) -> float:
    """Linear regression slope over values ordered oldest→newest. Returns 0 if < 2 points."""
    n = len(values)
    if n < 2:
        return 0.0
    xm = (n - 1) / 2.0
    ym = sum(values) / n
    num = sum((i - xm) * (v - ym) for i, v in enumerate(values))
    den = sum((i - xm) ** 2 for i in range(n))
    return num / den if den else 0.0

def _attach_bha_perf_trajectory(
    top: dict, race_type: str, bha_perf_lookup: dict[str, list]
) -> None:
    """Attach BHA surface trajectory badge to the top pick (observability only).

    Selects performance figures matching today's race surface:
      Chase / steeplechase → S figures
      Hurdle / NHF        → H figures (N fallback)
      Flat (turf or AWT)  → T figures preferred; falls back to A if T sparse
    Excludes zero figures (non-finishers). Requires >= 2 non-zero figures to compute slope.

    Writes: surf_traj_surface (str), surf_traj_n (int), surf_traj_latest_fig (int|None),
            surf_traj_slope (float|None), surf_traj_flag (str|None).
    Never raises.
    """
    import re as _re

    _defaults = {
        "surf_traj_surface": None,
        "surf_traj_n": 0,
        "surf_traj_latest_fig": None,
        "surf_traj_slope": None,
        "surf_traj_flag": "SPARSE",
    }

    if not bha_perf_lookup:
        top.update({k: v for k, v in _defaults.items() if k not in top})
        return

    _suffix_re = _re.compile(r"\s*\([A-Z]{2,4}\)\s*$")
    raw_name = (top.get("horse") or "").strip()
    norm = _suffix_re.sub("", raw_name).lower().strip()

    horse_figs = bha_perf_lookup.get(norm)
    if not horse_figs:
        top.update(_defaults)
        return

    rt = (race_type or "").lower()
    if "chase" in rt or "steeplechase" in rt:
        target_surfs = ["S"]
    elif "hurdle" in rt or "nhf" in rt or "nh flat" in rt or "national hunt flat" in rt:
        target_surfs = ["H", "N"]
    else:
        # Flat (turf or AWT): prefer whichever has more non-zero figures
        t_figs = [f for s, f in horse_figs if s == "T" and f is not None and f > 0]
        a_figs = [f for s, f in horse_figs if s == "A" and f is not None and f > 0]
        target_surfs = ["T", "A"] if len(t_figs) >= len(a_figs) else ["A", "T"]

    # Collect non-zero numeric figures on target surfaces, latest-first
    matched: list[tuple[str, int]] = []
    used_surf: str | None = None
    for surf in target_surfs:
        candidates = [(s, f) for s, f in horse_figs if s == surf and f is not None and f > 0]
        if candidates:
            matched = candidates
            used_surf = surf
            break

    if not matched:
        top.update(_defaults)
        return

    # latest_fig = first entry (position 0 = most recent)
    latest_fig = matched[0][1]
    nums = [f for _, f in matched]  # still latest-first
    nums_asc = list(reversed(nums))   # oldest-first for regression

    slope = _surf_traj_slope(nums_asc) if len(nums_asc) >= 2 else None

    if slope is None or len(nums_asc) < 2:
        flag = "SPARSE"
    elif slope > 5.0:
        flag = "ACCELERATING"
    elif slope > 2.0:
        flag = "PROGRESSIVE"
    elif slope >= -2.0:
        flag = "STABLE"
    elif slope >= -5.0:
        flag = "REGRESSING"
    else:
        flag = "DECLINING"

    top["surf_traj_surface"] = used_surf
    top["surf_traj_n"] = len(nums_asc)
    top["surf_traj_latest_fig"] = latest_fig
    top["surf_traj_slope"] = round(slope, 2) if slope is not None else None
    top["surf_traj_flag"] = flag

def _apply_bha_or_diff_to_rpdc(top: dict) -> None:
    """Post-attach BHA OR diff modifier for RPDC mark signals.

    Rules:
      BHA LOWERED ≥3pts + MARK_NEAR → add BHA_MARK_CONFIRMED, bump release_score +0.5
      BHA RAISED  ≥3pts + MARK_READY → add BHA_MARK_RAISED (suppressor evidence)
    Evidence-only — no gate change, no staking weight. Shadow signal.
    """
    flag = top.get("bha_or_diff_flag")
    magnitude = top.get("bha_or_diff_magnitude") or 0
    if not flag or magnitude < 3:
        return

    tags = list(top.get("rpdc_tags") or [])
    primary = top.get("rpdc_primary_tag") or ""

    if flag == "LOWERED" and "MARK_NEAR" in tags:
        if "BHA_MARK_CONFIRMED" not in tags:
            tags.append("BHA_MARK_CONFIRMED")
            top["rpdc_tags"] = tags
            top["rpdc_release_score"] = float(top.get("rpdc_release_score") or 0) + 0.5
            log.debug("BHA_MARK_CONFIRMED added for %s (lowered %dpts + MARK_NEAR)",
                      top.get("horse"), magnitude)

    elif flag == "RAISED" and "MARK_READY" in tags:
        if "BHA_MARK_RAISED" not in tags:
            tags.append("BHA_MARK_RAISED")
            top["rpdc_tags"] = tags
            log.debug("BHA_MARK_RAISED suppressor added for %s (raised %dpts + MARK_READY)",
                      top.get("horse"), magnitude)

def _attach_rpdc_from_row(top: dict, row: dict | None) -> None:
    """Attach RPDC tags to the top pick from an already loaded row."""
    if not row:
        _rpdc_defaults(top, status="no_data")
        return

    tags = row.get("rpdc_tags") or []
    top["rpdc_lookup_status"] = "attached"
    top["rpdc_lookup_detail"] = None
    top["rpdc_release_score"] = row.get("rpdc_release_score", 0)
    top["rpdc_cash_window_flag"] = bool(row.get("rpdc_cash_window_flag", False))
    top["rpdc_tag_count"] = int(row.get("rpdc_tag_count", 0))
    top["rpdc_tags"] = tags

    if "CASH_WINDOW" in tags:
        top["rpdc_primary_tag"] = "CASH_WINDOW"
    elif tags:
        top["rpdc_primary_tag"] = tags[0]
    else:
        top["rpdc_primary_tag"] = None

def _attach_rpdc(top: dict, race_id: str) -> None:
    """Look up RPDC tags for the top pick and attach as observability fields.
    Never raises — failures are explicit in rpdc_lookup_status."""
    horse_id = top.get("horse_id") or top.get("predicted_id", "")
    if not horse_id or not race_id or not _SB_URL:
        _rpdc_defaults(top, status="unavailable")
        return
    try:
        url = (
            f"{_SB_URL}/rest/v1/runner_release_candidates"
            f"?horse_id=eq.{horse_id}&race_id=eq.{race_id}&order=generated_at.desc&limit=2"
        )
        req = urllib.request.Request(url, headers=_SB_HDRS)
        with urllib.request.urlopen(req, timeout=5) as r:
            rows = json.loads(r.read().decode())
        if rows:
            row = rows[0]
            tags = row.get("rpdc_tags") or []
            if len(rows) > 1:
                top["rpdc_lookup_status"] = "ambiguous_latest"
                top["rpdc_lookup_detail"] = f"{len(rows)} rows matched; used newest by generated_at"
                log.warning(
                    "RPDC lookup ambiguous for race_id=%s horse_id=%s; using newest generated_at row", race_id, horse_id
                )
            else:
                top["rpdc_lookup_status"] = "attached"
                top["rpdc_lookup_detail"] = None
            top["rpdc_release_score"] = row.get("rpdc_release_score", 0)
            top["rpdc_cash_window_flag"] = bool(row.get("rpdc_cash_window_flag", False))
            top["rpdc_tag_count"] = int(row.get("rpdc_tag_count", 0))
            top["rpdc_tags"] = tags
            # Primary tag = first CASH_WINDOW if present, else highest-scored tag
            if "CASH_WINDOW" in tags:
                top["rpdc_primary_tag"] = "CASH_WINDOW"
            elif tags:
                top["rpdc_primary_tag"] = tags[0]
            else:
                top["rpdc_primary_tag"] = None
        else:
            _rpdc_defaults(top, status="no_data")
    except Exception as exc:
        log.warning("RPDC lookup failed for race_id=%s horse_id=%s: %s", race_id, horse_id, exc)
        _rpdc_defaults(top, status="lookup_failed", detail=str(exc))

def _rpdc_defaults(top: dict, *, status: str, detail: str | None = None) -> None:
    top.setdefault("rpdc_release_score", 0)
    top.setdefault("rpdc_cash_window_flag", False)
    top.setdefault("rpdc_tag_count", 0)
    top.setdefault("rpdc_primary_tag", None)
    top.setdefault("rpdc_tags", [])
    top["rpdc_lookup_status"] = status
    top["rpdc_lookup_detail"] = detail

def build_decision_card(race: dict, top: dict, second: dict, tier: str, reasons: list) -> str:
    course = race.get("course", "?").upper()
    off = race.get("off_time", "?")
    primary = top.get("horse", "?")
    contain = second.get("horse", "?") if second else "—"
    conf = top.get("confidence_level") or "low"
    action = TIER_ACTIONS[tier]
    label = TIER_LABELS[tier]
    prob = float(top.get("velo_prime_prob") or 0)
    gap = prob - float(second.get("velo_prime_prob") or 0)
    place = float(top.get("place_prob") or 0)

    lines = [
        f"{course} {off} | {label}",
        "─" * 34,
        f"PRIMARY:     {primary}",
        f"CONTAINMENT: {contain}",
        f"CONF:        {conf}",
        f"KEY:         prob {prob:.3f} | gap {gap:.3f} | place {place:.3f}",
        "SIGNALS:",
    ]
    for r in reasons[:4]:
        lines.append(f"  • {r}")
    lines.append(f"ACTION: {action}")
    arch = top.get("race_archetype")
    if arch:
        arch_conf = (top.get("archetype_confidence") or "?")[0].upper()
        arch_style = top.get("archetype_bet_style") or ""
        trap_mark = " ⚠ TRAP" if top.get("archetype_trap_flag") else ""
        lines.append(f"ARCHETYPE: [{arch}:{arch_conf}]{trap_mark}  {arch_style}")
    return "\n".join(lines)

def _signal_stack_float(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_prime_today.py')
        return default

def _norm_horse_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(name or "").lower())

def _resolve_signal_stack_runner(race: dict, top: dict) -> dict:
    runners = race.get("runners", []) or []
    top_horse_id = str(top.get("horse_id") or "")
    top_name = _norm_horse_name(top.get("horse") or "")

    for runner in runners:
        if top_horse_id and str(runner.get("horse_id") or "") == top_horse_id:
            return runner
    for runner in runners:
        runner_name = runner.get("horse_name") or runner.get("horse") or runner.get("name") or ""
        if top_name and _norm_horse_name(runner_name) == top_name:
            return runner
    return {}

def _resolve_signal_stack_odds(race: dict, top: dict) -> float | None:
    runner = _resolve_signal_stack_runner(race, top)
    for key in ("best_odds_decimal", "sp_dec", "odds_decimal"):
        val = _signal_stack_float(runner.get(key), 0.0)
        if val > 1.0:
            return val
    return None

def _signal_stack_badges_and_risks(race: dict, top: dict, tier: str) -> tuple[list[str], list[str]]:
    vp = _signal_stack_float(top.get("velo_prime_prob"), 0.0)
    mds = _signal_stack_float(top.get("market_deception_score"), 0.0)
    improve = _signal_stack_float(top.get("improvement_score"), 0.0)
    place_prob = _signal_stack_float(top.get("place_prob"), 0.0)
    odds = _resolve_signal_stack_odds(race, top)

    badges: list[str] = []
    risks: list[str] = []

    if vp >= 0.30 and tier == "A":
        badges.append("VP30_TIER_A")
    if mds > 0.50:
        badges.append("MDS_HIGH")
    if improve > 0.40:
        badges.append("IMPROVE_HIGH")
    if place_prob > 0.80:
        badges.append("PLACE_PROB_HIGH")
    if tier == "B" and vp < 0.30:
        badges.append("B_LOW_VP_SUPPRESS")

    if 0.20 <= vp < 0.30:
        risks.append(VP_DRAG_NOTE)
    if odds is not None and 3.0 <= odds <= 8.5:
        risks.append(MID_PRICE_NOTE)
    if odds is not None and odds < 3.0:
        risks.append(SHORT_FAV_NOTE)

    return badges, risks

def _render_signal_badge_line(badge_id: str) -> str:
    meta = SIGNAL_STACK_EVIDENCE[badge_id]
    return (
        f"{meta['icon']} {badge_id} — n={meta['n']} | SR={meta['sr']}% | "
        f"Frame={meta['frame']}% | {meta['status']}"
    )

def _build_place_signal_tg(scored: list, date_display: str) -> str:
    """Build a compact Telegram message for place signal operator visibility."""
    from collections import defaultdict
    from src.velo.place_signal_classifier import classify_from_verdict, PlaceSignal

    LABEL_ORDER = [
        "ELITE_PLACE_STACK",
        "STRONG_PLACE_STACK_PLUS",
        "STRONG_PLACE_STACK",
        "IMPROVE_PLACE_WATCH",
        "PLACE_SUPPORT_WATCH",
        "BASE_PLACE_TRUST",
    ]
    LABEL_SHORT = {
        "ELITE_PLACE_STACK":        "ELITE",
        "STRONG_PLACE_STACK_PLUS":  "STRONG+",
        "STRONG_PLACE_STACK":       "STRONG",
        "IMPROVE_PLACE_WATCH":      "IMPROVE_WATCH",
        "PLACE_SUPPORT_WATCH":      "PLACE_SUPPORT",
        "BASE_PLACE_TRUST":         "BASE_TRUST",
    }

    by_label: dict[str, list] = defaultdict(list)
    for race, preds, tier, _ in scored:
        if not preds:
            continue
        top = preds[0]
        sig = classify_from_verdict(top)
        if sig.place_stack_label not in LABEL_ORDER:
            continue
        course = (race.get("course") or "?").upper()
        off = race.get("off_time") or "?"
        vp = float(top.get("velo_prime_prob") or 0)
        mds = float(top.get("market_deception_score") or 0)
        badges = " ".join(f"[{b}]" for b in sig.badges)
        mpo = f" min{sig.min_place_odds:.2f}" if sig.min_place_odds else ""
        by_label[sig.place_stack_label].append(
            f"• {top.get('horse','?')} — {course} {off} | VP={vp:.3f} | MDS={mds:.3f}{mpo} | {badges}"
        )

    active_labels = [lbl for lbl in LABEL_ORDER if by_label.get(lbl)]
    if not active_labels:
        return ""

    lines = [
        f"PLACE SIGNALS — {date_display}",
        "LIVE OPERATOR VISIBILITY ONLY",
        "─" * 34,
    ]
    for lbl in active_labels:
        short = LABEL_SHORT[lbl]
        rows = by_label[lbl]
        lines.append(f"{short} ({len(rows)})")
        lines.extend(rows)
        lines.append("")

    lines += [
        "─" * 34,
        "STATUS: LIVE_OPERATOR_VISIBILITY_ONLY",
        "NO STAKING. NO BETFAIR. NO EXECUTION.",
    ]
    return "\n".join(lines)

def render_signal_attribution_panel(race: dict, top: dict, tier: str, compact: bool = False) -> str:
    vp = _signal_stack_float(top.get("velo_prime_prob"), 0.0)
    mds = _signal_stack_float(top.get("market_deception_score"), 0.0)
    improve = _signal_stack_float(top.get("improvement_score"), 0.0)
    place_prob = _signal_stack_float(top.get("place_prob"), 0.0)
    badges, risks = _signal_stack_badges_and_risks(race, top, tier)

    if compact:
        badge_text = " | ".join(badges) if badges else "none"
        risk_text = " | ".join(risks) if risks else "none"
        return (
            f"  SIGNAL STACK: VP {vp:.3f} | Tier {tier}\n"
            f"  badges {badge_text}\n"
            f"  sidecar MDS {mds:.3f} | IMP {improve:.3f} | PLACE {place_prob:.3f}\n"
            f"  risk {risk_text}\n"
            f"  {SIGNAL_STACK_OPERATOR_NOTE}"
        )

    lines = [
        "VÉLØ SIGNAL STACK",
        f"PICK:        {top.get('horse', '?')}",
        f"VP:          {vp:.3f}",
        f"TIER:        {tier}",
        "LANES:",
    ]
    if badges:
        for badge_id in badges:
            lines.append(_render_signal_badge_line(badge_id))
    else:
        lines.append("— no candidate-lane badge triggered")

    lines.extend(
        [
            "SIDECAR:",
            f"MDS:         {mds:.3f}",
            f"IMPROVE:     {improve:.3f}",
            f"PLACE:       {place_prob:.3f}",
            "RISK FLAGS:",
        ]
    )
    if risks:
        lines.extend(risks)
    else:
        lines.append("— none")
    lines.append(f"STATUS:      {SIGNAL_STACK_OPERATOR_NOTE}")
    return "\n".join(lines)

def build_governed_card(
    race: dict, top: dict, second: dict, tier: str, reasons: list[str], source: str, requested_date: str
) -> str:
    """
    Builds a high-fidelity decision card for Telegram.
    Includes source truth, anti-cache guards, and operational depth.
    """
    course = race.get("course", "?").upper()
    off = race.get("off_time", "?")
    actual_date = race.get("date", "?")

    # Anti-Cache Guard
    cache_warning = ""
    if requested_date != actual_date:
        cache_warning = "🚨 *CACHE MISMATCH / NON-LIVE* 🚨\n"

    # Operational Depth
    prob_gap = float(top.get("velo_prime_prob", 0)) - float(second.get("velo_prime_prob", 0))
    mds = top.get("market_deception_score", 0)
    assigned = top.get("assigned_product", "UNKNOWN")
    allowed = "YES" if top.get("execution_allowed") else "NO"
    signal_panel = render_signal_attribution_panel(race, top, tier)

    return f"""{cache_warning}🛡️ *{course} {off} | {assigned}*
──────────────────────────────────
PRIMARY:     {top.get("horse", "?")}
TIER:        {tier}
CONFIDENCE:  {top.get("confidence_level", "NORMAL").upper()}
PROB GAP:    {prob_gap:.4f}
MDS (DECOY): {mds:.4f}
EXECUTION:   {allowed}
{signal_panel}
REASONS:     {", ".join(reasons)}
SOURCE:      {source}
DATE:        {actual_date}
──────────────────────────────────
"""

def card_overall_label(a: int, b: int, total: int) -> str:
    actionable = a + b
    if total == 0:
        return "no data"
    ratio = actionable / total
    if a > 0 and ratio >= 0.25:
        return "strong card"
    if actionable > 0 and ratio >= 0.15:
        return "selective card"
    if b > 0:
        return "lean card — selective only"
    return "weak card — pass"

def _derive_rpd_evidence(runner: dict, race: dict, runner_rpdc: dict = None) -> tuple[list, bool, bool]:
    """
    Derive RPD-C evidence codes from a normalized runner dict.
    Returns (evidence_codes, market_shortening, won_last_time).

    Evidence is derived conservatively — only from clearly available fields.
    Missing or ambiguous data defaults to H (Honest) via engine fallback.
    market_shortening is always False here (no intraday movement data available).
    """
    evidence = []
    runner_rpdc = runner_rpdc or {}

    # Form string — only digit characters
    form_raw = str(runner.get("form", "") or "")
    form_digits = [c for c in form_raw if c.isdigit()]

    # won_last_time: last meaningful figure is "1"
    won_last_time = bool(form_digits) and form_digits[-1] == "1"

    # no form reference: fewer than 2 runs on record → S evidence
    if len(form_digits) < 2:
        evidence.append("no_form_reference")

    # declining_positions: last 3 non-zero positions strictly worsening → E evidence
    if len(form_digits) >= 3:
        last3 = [int(d) for d in form_digits[-3:] if d != "0"]
        if len(last3) == 3 and last3[0] < last3[1] < last3[2]:
            evidence.append("declining_positions")

    # Form reversal detection (P2 fix)
    rpdc_tags = runner_rpdc.get("rpdc_tags") or []
    if "FORM_REVERSAL" in rpdc_tags:
        try:
            odds = float(runner.get("best_odds_decimal") or 0)
            if 3.0 <= odds <= 9.0:
                evidence.append("form_reversal")
        except Exception:
            import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_prime_today.py')
            pass

    # consistent_form: last 4 non-zero positions within a 2-position band → H evidence
    if len(form_digits) >= 4:
        last4 = [int(d) for d in form_digits[-4:] if d != "0"]
        if last4 and (max(last4) - min(last4)) <= 2:
            evidence.append("consistent_form")

    # Days since last run (if populated by normalizer)
    days = runner.get("days_since_last_run")
    if days is not None:
        try:
            days = int(days)
            if days >= 60:
                evidence.append("long_absence")  # P evidence
            elif days < 10:
                evidence.append("quick_turnaround")  # E evidence
        except (ValueError, TypeError):
            import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_prime_today.py')
            pass

    # Gear additions: visor, cheekpieces, tongue-tie, hood → T evidence
    gear = str(runner.get("gear", "") or "").lower()
    if any(kw in gear for kw in ["visor", "cheek", "tongue", "hood", "blinkers"]):
        evidence.append("gear_additions")

    # Market volatility: very long price (20+) → S evidence
    try:
        odds = float(runner.get("best_odds_decimal") or 0)
        if odds >= 20.0:
            evidence.append("market_volatility")
    except (ValueError, TypeError):
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/run_prime_today.py')
        pass

    return evidence, False, won_last_time
