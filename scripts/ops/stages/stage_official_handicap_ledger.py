def run_official_handicap_ledger(normalized, date_str: str, commit_sha: str, racecard_source: str, persistence_enabled: bool, db, ROOT) -> None:
    try:
        from src.velo.official_handicap_ledger import (
            build_rows as _build_rows,
            coverage_report as _coverage_report,
            persist_canonical_then_write_diagnostics as _persist_bundle,
        )
        import logging
        log = logging.getLogger(__name__)

        _rows = _build_rows(normalized, race_date=date_str, code_sha=commit_sha, source_fallback=racecard_source)
        _report = _coverage_report(_rows, race_date=date_str, code_sha=commit_sha)
        _result = {"attempted": 0, "inserted": 0, "existing": 0}
        _report_result = {"attempted": 0, "inserted": 0, "existing": 0}
        _durable_status = "SKIPPED_NO_DURABLE_PERSISTENCE"
        _report_status = "SKIPPED_NO_DURABLE_PERSISTENCE"
        _diagnostics_status = "SKIPPED_NO_DURABLE_PERSISTENCE"

        if persistence_enabled and db:
            _bundle = _persist_bundle(_rows, report=_report, client=db, output_dir=ROOT / "data" / "official_handicap_ledger")
            _result = _bundle["rows"]
            _report_result = _bundle["report"]
            _durable_status = _bundle["durable_status"]
            _report_status = _bundle["report_status"]
            _diagnostics_status = _bundle["diagnostics_status"]
        else:
            _result["attempted"] = len(_rows)
            _report_result["attempted"] = 1

        print(
            "  Official Handicap Ledger: "
            f"durable_rows={_result} durable_report={_report_result} "
            f"durable_status={_durable_status} report_status={_report_status} "
            f"diagnostics={_diagnostics_status} "
            f"status={_report['coverage_status_counts']} "
            "shadow-only"
        )
    except Exception as _err:
        import logging
        logging.getLogger(__name__).warning("Official Handicap Ledger persistence failed without affecting Prime: %s", _err)
        print(f"  Official Handicap Ledger: FAIL_CLOSED ({_err})")
