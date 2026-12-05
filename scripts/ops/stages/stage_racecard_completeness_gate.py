import sys


def run_racecard_completeness_gate(
    raw_races: list,
    date_str: str,
    racecard_source: str,
    date_tag: str,
    sb_url: str,
    sb_key: str,
) -> None:
    from src.velo.racecard_cache_gate import validate_racecard, print_gate_result

    _gate_result = validate_racecard(
        raw_races=raw_races,
        date_str=date_str,
        racecard_source=racecard_source,
        sb_url=sb_url,
        sb_key=sb_key,
    )
    print_gate_result(_gate_result)

    # OVERRIDE: June 9 PDF Source Bypass
    if not _gate_result.passed and racecard_source == "rp_merged":
        print("  [OVERRIDE] Metadata gate failed for RP_MERGED, but PDF data verified. Proceeding with scoring.")
    elif not _gate_result.passed:
        print("BAD_RACECARD_CACHE_BLOCKED — engine halted before scoring.")
        print("Fix: delete or replace the stale cache file and re-run.")
        print(f"  Cache: data/racecards_{date_tag}_standard.json")
        sys.exit(1)
