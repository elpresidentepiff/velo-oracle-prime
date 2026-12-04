"""
VÉLØ Race Voice — natural language explanation generator.

Tells the story of the race (archetype, pace dynamics) and the story of the horse
(structural pattern, readiness, improvement, ground form) using the full richness
of the VELO verdict. Focus: understanding the race, not quoting the market.
"""
from __future__ import annotations


# ── Vocabulary maps ───────────────────────────────────────────────────────────

_ARCHETYPE_RACE = {
    "chaos":         "Open, unstable race — field lacks a clear leader.",
    "public trap":   "False-favourite warning — market consensus looks wrong here.",
    "structure":     "Form race — the figures back a logical outcome.",
    "value":         "Market pricing is off — value is on offer today.",
    "momentum":      "In-running race — pace will shape who wins.",
    "first time":    "Debutant or first-time conditions — form is thin.",
}

_PACE_LABEL = {
    "hot_pace":      "Hot pace expected",
    "slow_pace":     "Slow tempo expected",
    "even_neutral":  "Neutral pace",
    "contested":     "Contested pace",
    "unknown":       "",
}

_RPDC_NARRATIVE = {
    "STABLE_WARM":        "stable is in form and horse is live in the yard",
    "CYCLE_RUN_1":        "first run of a fresh cycle — typically improves sharply from here",
    "CYCLE_RUN_2":        "second run of the cycle — peak window is now",
    "FRESH_RETURN":       "returning from a layoff — fitness trajectory is positive",
    "PLACE_FORM":         "consistent placer looking to convert",
    "MARK_READY":         "handicap mark looks ready to exploit",
    "VALUE_POSITIVE":     "structural value reading is strong",
    "CASH_WINDOW":        "in the cash-run window",
}

_READINESS_LABEL = {
    "peaking":  "at peak readiness",
    "ready":    "fit and ready",
    "warming":  "in the warming phase of its fitness cycle",
    "cooling":  "possibly past peak — dropping back",
    "unknown":  "",
}

_NDS_LABEL = {
    "hype_favorite":  "The race favourite looks overcooked by our disruption model.",
    "value_drift":    "Market drift is pointing away from true form.",
    "none":           "",
    "":               "",
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _archetype_sentence(label: str) -> str:
    if not label:
        return ""
    low = label.lower()
    for key, text in _ARCHETYPE_RACE.items():
        if key in low:
            return text
    return ""


def _rpdc_narrative(tags: list[str]) -> str:
    """Return the most meaningful RPDC phrase from the tag list."""
    for tag in (tags or []):
        phrase = _RPDC_NARRATIVE.get(tag)
        if phrase:
            return phrase
    return ""


def _ground_sentence(formfav_facts: dict, going: str) -> str:
    """Build a one-phrase ground form summary from formfav conditions data."""
    conditions = (formfav_facts.get("stats") or {}).get("conditions") or {}
    going_key = (going or "").lower().split()[0]  # "good to soft" → "good"
    cond_map = {
        "good":    conditions.get("good"),
        "soft":    conditions.get("soft"),
        "heavy":   conditions.get("heavy"),
        "firm":    conditions.get("firm"),
        "fast":    conditions.get("fast"),
        "yielding": conditions.get("soft"),
    }
    cond = cond_map.get(going_key) or conditions.get("good") or {}
    starts = int(cond.get("starts") or 0)
    wins   = int(cond.get("wins") or 0)
    places = int(cond.get("places") or 0)
    place_pct = float(cond.get("placePercent") or 0)
    if starts == 0:
        return ""
    if wins > 0:
        return f"handles {going_key} ground well ({wins}w/{starts} starts)"
    if place_pct >= 0.4 and places > 0:
        return f"good place record on {going_key} ground ({places}p/{starts} starts)"
    if starts >= 4:
        return f"experienced on {going_key} ground ({starts} runs, yet to win)"
    return ""


def _canonical_history_sentence(ch: dict) -> str:
    """One sentence from the canonical history block."""
    if not ch:
        return ""
    days = ch.get("days_since_last_run")
    win_rate = ch.get("win_rate") or 0
    last_pos = ch.get("last_position")
    course_runs = ch.get("course_runs") or 0
    course_wr = ch.get("course_win_rate")

    parts = []
    if last_pos == 1:
        parts.append("won last time out")
    elif last_pos and last_pos <= 3:
        parts.append(f"placed last run (P{int(last_pos)})")
    if days and days <= 7:
        parts.append(f"very quick turnaround ({days}d)")
    elif days and days >= 90:
        parts.append(f"returning from a {days}-day absence")
    if course_runs >= 2 and course_wr and course_wr >= 0.25:
        pct = int(course_wr * 100)
        parts.append(f"likes this course ({pct}% win rate, {course_runs} runs)")
    elif course_runs == 0:
        parts.append("course debutant")

    if not parts and win_rate >= 0.25:
        pct = int(win_rate * 100)
        parts.append(f"career win rate {pct}%")

    return ", ".join(parts) if parts else ""


def _trainer_sentence(top_pick: dict) -> str:
    runs = top_pick.get("trainer_course_runners") or 0
    win_pct = top_pick.get("trainer_course_win_pct")
    if runs and runs >= 5 and win_pct is not None:
        pct = int(float(win_pct) * 100)
        if pct >= 20:
            return f"trainer strikes at {pct}% at this course"
    return ""


def _improvement_phrase(improvement: float) -> str:
    if improvement >= 0.20:
        return "strong improvement profile — form-line is rising sharply"
    if improvement >= 0.12:
        return "positive improvement signal"
    if improvement >= 0.07:
        return "mild improvement in the figures"
    return ""


def _mds_phrase(mds: float) -> str:
    if mds >= 0.40:
        return "high MDS reading — market price is masking the true form"
    if mds >= 0.18:
        return "MDS flags possible market underestimation"
    return ""


def _assessment_phrase(tier: str, confidence: str, archetype_bet_style: str) -> str:
    bet_style = (archetype_bet_style or "").lower()
    if bet_style == "watch":
        return "VELO says: watch only — not a conviction bet."
    if bet_style in ("act", "fire", "stake"):
        return "VELO says: viable stake — form and structure agree."
    if tier == "A":
        return "Tier A — highest conviction."
    if tier == "B":
        return "Tier B — solid selection."
    if tier == "C":
        return "Tier C — tentative, field is open."
    return ""


# ── Main entry ────────────────────────────────────────────────────────────────

def generate_decision_explanation(top_pick: dict, race_context: dict) -> str:
    """
    Generate a racing analyst voice for the VELO Prime top pick.
    Uses full verdict fields including rich_context_shadow families.
    Returns 3–5 readable sentences about the race and the horse.
    """
    horse     = top_pick.get("horse", "The selection")
    tier      = top_pick.get("tier") or (race_context.get("tier") if race_context else None) or ""
    confidence = top_pick.get("confidence_level") or "low"

    archetype_label    = top_pick.get("archetype_label") or ""
    archetype_rationale = top_pick.get("archetype_rationale") or []
    archetype_bet_style = top_pick.get("archetype_bet_style") or ""
    chain_pace_shape   = top_pick.get("chain_pace_shape") or "unknown"
    nds_narrative      = top_pick.get("nds_narrative") or ""

    rpdc_primary  = top_pick.get("rpdc_primary_tag") or ""
    rpdc_tags     = top_pick.get("rpdc_tags") or []
    horse_state   = top_pick.get("horse_state") or {}
    readiness     = horse_state.get("readiness_state") if isinstance(horse_state, dict) else ""
    improvement   = float(top_pick.get("improvement_score") or 0.0)
    mds           = float(top_pick.get("market_deception_score") or 0.0)
    doctrines     = top_pick.get("doctrines_fired") or []

    # Race context keys
    course   = (race_context.get("course") or top_pick.get("course") or "") if race_context else top_pick.get("course") or ""
    going    = (race_context.get("going") or "") if race_context else ""
    distance = (race_context.get("distance") or race_context.get("dist") or "") if race_context else ""

    # Rich context shadow families (data-only, available even before model fit)
    rc         = top_pick.get("rich_context_shadow") or {}
    families   = rc.get("families") or {}
    ff         = families.get("formfav_raw_facts") or {}
    ch         = families.get("canonical_history") or {}
    hj         = families.get("horse_journey_facts") or {}

    form_string = ff.get("form") or ""

    sentences: list[str] = []

    # ── 1. Race character ─────────────────────────────────────────────────────
    arch_text = _archetype_sentence(archetype_label)
    pace_text = _PACE_LABEL.get(chain_pace_shape, "")
    nds_text  = _NDS_LABEL.get(nds_narrative, "")

    race_parts = []
    if arch_text:
        race_parts.append(arch_text)
    if pace_text:
        race_parts.append(pace_text + ".")
    if nds_text:
        race_parts.append(nds_text)
    if race_parts:
        sentences.append(" ".join(race_parts))

    # ── 2. Horse structural identity ─────────────────────────────────────────
    rpdc_text    = _rpdc_narrative(rpdc_tags)
    readiness_text = _READINESS_LABEL.get(readiness, "")
    history_text   = _canonical_history_sentence(ch)

    horse_parts = []
    if form_string:
        horse_parts.append(f"{horse} comes here on form {form_string}")
    else:
        horse_parts.append(horse)

    if rpdc_text:
        horse_parts.append(rpdc_text)
    if readiness_text and readiness not in ("warming",):  # warming is baseline, only note peaking/ready
        horse_parts.append(readiness_text)
    if history_text:
        horse_parts.append(history_text)

    if len(horse_parts) > 1:
        sentences.append(horse_parts[0] + " — " + ", ".join(horse_parts[1:]) + ".")

    # ── 3. Ground and trainer form ─────────────────────────────────────────
    ground_text  = _ground_sentence(ff, going)
    trainer_text = _trainer_sentence(top_pick)
    extra_parts  = [t for t in [ground_text, trainer_text] if t]
    if extra_parts:
        sentences.append("Flags: " + "; ".join(extra_parts) + ".")

    # ── 4. Signal strength ─────────────────────────────────────────────────
    signal_parts = []
    imp_text = _improvement_phrase(improvement)
    mds_text_phrase = _mds_phrase(mds)
    if imp_text:
        signal_parts.append(imp_text)
    if mds_text_phrase:
        signal_parts.append(mds_text_phrase)
    if doctrines and doctrines != ["SHADOW_TRACKING"]:
        doctrine_names = [d.replace("_", " ").title() for d in doctrines]
        signal_parts.append("Doctrines: " + ", ".join(doctrine_names))
    if signal_parts:
        sentences.append(signal_parts[0].capitalize() + ("; " + "; ".join(signal_parts[1:]) if len(signal_parts) > 1 else "") + ".")

    # ── 5. Assessment ──────────────────────────────────────────────────────
    assess = _assessment_phrase(tier, confidence, archetype_bet_style)
    if assess:
        sentences.append(assess)

    # ── Fallback: ensure at least two sentences ────────────────────────────
    if len(sentences) < 2:
        sentences.append("Both probabilistic and structural signals agree on this selection.")

    return " ".join(sentences)
