from datetime import UTC, datetime


def run_normalize_races(races_with_runners: list, _gate, _timer) -> list:
    from workers.racing_api_normalizer import normalize_race

    # ── STEP 2: Normalize ALL races before any scoring ────────────────────────
    print("\nSTEP 2: Normalize (canonical schema — no raw payloads to workers)")
    normalized = []
    fetch_time = datetime.now(UTC).isoformat()
    for r in races_with_runners:
        n = normalize_race(r)
        if n.get("runners"):
            n["fetch_timestamp"] = fetch_time
            normalized.append(n)
    print(f"  Normalized: {len(normalized)} races")
    _n_runners_total = sum(len(r.get("runners", [])) for r in normalized)
    _timer.mark("normalize", races=len(normalized), runners=_n_runners_total)
    _gate("normalize", "COMPLETED" if len(normalized) >= 1 else "FAILED", races=len(normalized))

    # ── STEP 2b: UK/IRE jurisdiction filter ──────────────────────────────
    # Jurisdiction is resolved canonically by normalize_race() via _resolve_jurisdiction().
    # Raw API region "GB" → "uk", "IRE" → "ire", anything else → "other"/"unknown".
    # We score only UK and Irish racing. France/HK/US are out of scope for VÉLØ.
    pre_filter = len(normalized)
    normalized = [r for r in normalized if r.get("jurisdiction") in ("uk", "ire")]
    filtered_out = pre_filter - len(normalized)
    if filtered_out:
        print(f"  Jurisdiction filter: kept {len(normalized)} UK/IRE races, dropped {filtered_out} other/unknown")
    else:
        print(f"  Jurisdiction filter: {len(normalized)} UK/IRE races (no other jurisdictions in feed)")

    return normalized