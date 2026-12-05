"""Extracted from run_prime_today.py by VELORIUM."""

from pathlib import Path

ROOT = Path(__file__).parent.parent.parent.parent

from src.velo.racecard_loader import load_racecards as _racecard_load  # noqa: E402


def load_racecards(date_tag: str, date_str: str, source: str | None = None) -> tuple[list, str]:
    """Delegate to src.velo.racecard_loader.load_racecards with runtime constants."""
    races, src_label = _racecard_load(
        date_tag=date_tag,
        date_str=date_str,
        data_root=ROOT / "data",
        source=source,
    )
    n_races = len(races)
    n_runners = sum(len(r.get("runners", [])) for r in races)
    if src_label == "rp_merged":
        print(f"  source: RP_MERGED ({n_races} races built from Racing Post HTML files, {n_runners} runners)")
    elif src_label == "cache":
        print(f"  source: CACHE ({n_races} races)")
    return races, src_label


def _emit_daily_truth_packet(target_date: str, *, repair_local_archive: bool) -> None:
    """Best-effort daily truth packet emission after scoring completes."""
    try:
        from velo_daily_run_truth_watchdog import write_report

        report = write_report(target_date, repair_local_archive=repair_local_archive)
        print(f"  Daily truth packet: {Path(report['json_path']).name}")
    except Exception as exc:
        print(f"  Daily truth packet skipped: {exc}")
