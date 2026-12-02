import json
import re
from pathlib import Path

from src.velo.official_handicap_ledger import (
    COVERAGE_FIELDS,
    REPORT_PERSISTED_FIELDS,
    REPORT_REQUIRED_FIELDS,
    build_rows,
    build_runner_row,
    coverage_report,
    persist_canonical_then_write_diagnostics,
    persist_supabase_report,
    persist_supabase_rows,
    write_local_artifacts,
)


def _race(**overrides):
    race = {"race_id": "race-1", "date": "2026-12-01", "off_time": "2.30", "fetch_timestamp": "2026-12-01T10:00:00+00:00", "source": "racing_post_account_racecard_capture", "race_name": "Example Handicap", "rating_band": "0-70", "race_class": "Class 5", "type": "Flat", "course": "Example", "course_id": "1", "distance_f": "8", "going": "Good", "surface": "Turf", "runners": [{"horse_id": "1", "horse_name": "A", "official_rating": 68, "weight_lbs": 140}, {"horse_id": "2", "horse_name": "B", "official_rating": 65, "weight_lbs": 134}]}
    race.update(overrides)
    return race


def test_builds_time_safe_handicap_row_without_model_fields():
    race = _race()
    row = build_runner_row(race=race, runner=race["runners"][0], race_date="2026-12-01", code_sha="abc")
    assert row["captured_pre_off"] is True
    assert (row["official_rating"], row["rating_band_lower"], row["rating_band_upper"]) == (68, 0, 70)
    assert (row["top_weight_lbs"], row["pounds_from_top"], row["out_of_handicap"]) == (140, 0, False)
    assert row["production_influence"] is False and row["paper_sim_only"] is True
    assert "probability" not in row


def test_out_of_handicap_and_allowances_are_factual_not_invented():
    race = _race(rating_band="66-80")
    runner = {"horse_id": "3", "horse_name": "C", "official_rating": 65, "weight_lbs": "8-7", "jockey_claim_lbs": 3, "penalty_lbs": 2}
    race["runners"] = [runner, {"horse_id": "2", "horse_name": "B", "official_rating": 80, "weight_lbs": "9-7"}]
    row = build_runner_row(race=race, runner=runner, race_date="2026-12-01", code_sha="abc")
    assert (row["carried_weight_lbs"], row["top_weight_lbs"], row["pounds_from_top"]) == (119, 133, 14)
    assert row["out_of_handicap"] is True
    assert (row["jockey_claim_lbs"], row["penalty_lbs"], row["wfa_allowance_lbs"]) == (3, 2, None)


def test_missing_source_facts_remain_partial_and_not_preoff():
    race = _race(fetch_timestamp=None, off_time="", rating_band=None)
    runner = {"horse_id": "1", "horse_name": "A", "official_rating": None, "weight_lbs": None}
    race["runners"] = [runner]
    row = build_runner_row(race=race, runner=runner, race_date="2026-12-01", code_sha="abc")
    assert row["coverage_status"] == "PARTIAL" and row["captured_pre_off"] is False
    assert row["official_rating"] is None
    assert {"source_captured_at", "race_off_time_utc"}.issubset(row["missing_fields"])


def test_post_off_capture_is_explicitly_not_preoff_safe():
    race = _race(fetch_timestamp="2026-12-01T15:00:00+00:00")
    row = build_runner_row(race=race, runner=race["runners"][0], race_date="2026-12-01", code_sha="abc")
    assert row["captured_pre_off"] is False
    assert "captured_pre_off" in row["missing_fields"]
    assert row["coverage_status"] == "PARTIAL"


def test_non_handicap_preserves_not_applicable_band_semantics():
    race = _race(race_name="Example Novice Stakes", rating_band=None, is_handicap=False)
    row = build_runner_row(race=race, runner=race["runners"][0], race_date="2026-12-01", code_sha="abc")
    assert row["is_handicap"] is False
    assert row["out_of_handicap"] is None and row["above_rating_band"] is None
    assert row["field_coverage"]["out_of_handicap"] is True
    assert row["field_coverage"]["above_rating_band"] is True


def test_ledger_identity_is_stable_but_changes_with_facts():
    race = _race()
    first = build_runner_row(race=race, runner=race["runners"][0], race_date="2026-12-01", code_sha="a")
    second = build_runner_row(race=race, runner=race["runners"][0], race_date="2026-12-01", code_sha="different")
    changed_race = _race()
    changed_race["runners"][0]["official_rating"] = 69
    changed = build_runner_row(race=changed_race, runner=changed_race["runners"][0], race_date="2026-12-01", code_sha="a")
    assert first["input_sha256"] == second["input_sha256"] != changed["input_sha256"]


def test_report_and_local_artifacts_count_facts(tmp_path):
    rows = build_rows([_race()], race_date="2026-12-01", code_sha="abc")
    report = coverage_report(rows, race_date="2026-12-01", code_sha="abc")
    rows_path, report_path = write_local_artifacts(rows, report=report, output_dir=tmp_path)
    assert report["runner_count"] == 2 and report["field_coverage"]["official_rating"]["captured"] == 2
    assert len(rows_path.read_text().splitlines()) == 2
    assert json.loads(report_path.read_text())["report_sha256"] == report["report_sha256"]


def test_coverage_report_declares_every_field_including_zero_coverage():
    race = _race()
    for key in ("wfa_allowance_lbs", "jockey_claim_lbs", "penalty_lbs"):
        race["runners"][0].pop(key, None)
        race["runners"][1].pop(key, None)
    report = coverage_report(build_rows([race], race_date="2026-12-01", code_sha="abc"), race_date="2026-12-01", code_sha="abc")
    assert set(report) == REPORT_REQUIRED_FIELDS == REPORT_PERSISTED_FIELDS
    assert report["declared_coverage_fields"] == list(COVERAGE_FIELDS)
    assert set(report["field_coverage"]) == set(COVERAGE_FIELDS)
    assert report["field_coverage"]["wfa_allowance_lbs"] == {"captured": 0, "total": 2, "pct": 0.0}
    assert report["pre_off_safe_count"] == 2


def test_persisted_report_contract_matches_the_unapplied_migration_columns():
    rows = build_rows([_race()], race_date="2026-12-01", code_sha="abc")
    report = coverage_report(rows, race_date="2026-12-01", code_sha="abc")
    ddl_path = Path(__file__).parents[1] / "supabase" / "migrations" / "20261201203915_create_official_handicap_ledger.sql"
    ddl = ddl_path.read_text(encoding="utf-8")
    report_table = ddl.split("create table if not exists public.official_handicap_ledger_reports", 1)[1].split("\n);", 1)[0]
    assert set(report) == REPORT_PERSISTED_FIELDS
    for field in REPORT_PERSISTED_FIELDS:
        assert re.search(rf"^\s*{re.escape(field)}\s+", report_table, re.MULTILINE), field


class _Response:
    data = []


class _Query:
    def upsert(self, rows, **kwargs):
        self.rows, self.kwargs = rows, kwargs
        return self

    def execute(self):
        return _Response()


class _Client:
    def __init__(self):
        self.query = _Query()

    def table(self, table):
        assert table in {"official_handicap_ledger", "official_handicap_ledger_reports"}
        self.table_name = table
        return self.query


class _ReportFailureQuery(_Query):
    def execute(self):
        raise RuntimeError("report table unavailable")


class _ReportFailureClient(_Client):
    def __init__(self):
        super().__init__()
        self.report_query = _ReportFailureQuery()
        self.tables = []

    def table(self, table):
        self.tables.append(table)
        if table == "official_handicap_ledger_reports":
            return self.report_query
        return super().table(table)


def test_supabase_persistence_is_insert_only_by_identity_and_hash():
    client = _Client()
    rows = build_rows([_race()], race_date="2026-12-01", code_sha="abc")
    assert persist_supabase_rows(rows, client=client) == {"attempted": 2, "inserted": 0, "existing": 2}
    assert client.table_name == "official_handicap_ledger"
    assert client.query.kwargs == {"on_conflict": "race_id,horse_id,input_sha256", "ignore_duplicates": True}


def test_daily_report_persistence_is_insert_only_by_date_and_content_hash():
    client = _Client()
    rows = build_rows([_race()], race_date="2026-12-01", code_sha="abc")
    report = coverage_report(rows, race_date="2026-12-01", code_sha="abc")
    assert persist_supabase_report(report, client=client) == {"attempted": 1, "inserted": 0, "existing": 1}
    assert client.table_name == "official_handicap_ledger_reports"
    assert client.query.kwargs == {"on_conflict": "race_date,report_sha256", "ignore_duplicates": True}


def test_local_diagnostic_write_failure_cannot_block_durable_insert(tmp_path):
    client = _Client()
    rows = build_rows([_race()], race_date="2026-12-01", code_sha="abc")
    report = coverage_report(rows, race_date="2026-12-01", code_sha="abc")

    def fail_local_writer(*_args, **_kwargs):
        raise OSError("diagnostics volume unavailable")

    result = persist_canonical_then_write_diagnostics(
        rows,
        report=report,
        client=client,
        output_dir=tmp_path,
        local_writer=fail_local_writer,
    )
    assert result["durable_status"] == "PERSISTED"
    assert result["rows"] == {"attempted": 2, "inserted": 0, "existing": 2}
    assert result["report"] == {"attempted": 1, "inserted": 0, "existing": 1}
    assert result["diagnostics_status"] == "FAILED"
    assert result["diagnostics_error_type"] == "OSError"


def test_report_failure_preserves_durable_rows_and_skips_diagnostics(tmp_path):
    client = _ReportFailureClient()
    rows = build_rows([_race()], race_date="2026-12-01", code_sha="abc")
    report = coverage_report(rows, race_date="2026-12-01", code_sha="abc")
    local_writer_called = False

    def unexpected_local_writer(*_args, **_kwargs):
        nonlocal local_writer_called
        local_writer_called = True
        raise AssertionError("diagnostics must not run after report failure")

    result = persist_canonical_then_write_diagnostics(
        rows,
        report=report,
        client=client,
        output_dir=tmp_path,
        local_writer=unexpected_local_writer,
    )
    assert client.tables == ["official_handicap_ledger", "official_handicap_ledger_reports"]
    assert result["durable_status"] == "ROWS_PERSISTED_REPORT_FAILED"
    assert result["rows"] == {"attempted": 2, "inserted": 0, "existing": 2}
    assert result["report_status"] == "FAILED"
    assert result["report_error_type"] == "RuntimeError"
    assert result["diagnostics_status"] == "SKIPPED_REPORT_PERSISTENCE_FAILED"
    assert local_writer_called is False
