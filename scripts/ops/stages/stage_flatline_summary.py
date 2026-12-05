def run_flatline_summary(flatlines: list, scored: list, _flatline_summary_for_run) -> dict:
    _flatline_summary = _flatline_summary_for_run(flatlines, total_races=len(scored))
    if flatlines:
        print(
            f"\n  RP_FEATURE_FLATLINE: {_flatline_summary['flatline_count']}/{_flatline_summary['total_races']} races "
            f"({_flatline_summary['flatline_pct']:.1%}) — "
            f"{_flatline_summary['majority_tied_count']} majority tied"
        )
        for _fl in flatlines:
            print(f"    {_fl['race_id']}: {_fl['warning'][:100]}")
    else:
        print(f"\n  RP_FEATURE_FLATLINE: 0/{len(scored)} races — VP well-differentiated")
    return _flatline_summary
