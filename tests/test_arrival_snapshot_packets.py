"""Contracts for Horse Arrival Snapshot evidence collection."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).parents[1]
MODULE_PATH = ROOT / "scripts" / "ops" / "build_arrival_snapshot_packets.py"
SPEC = importlib.util.spec_from_file_location("arrival_snapshot_packets", MODULE_PATH)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_requires_durable_rp_source_timestamp_not_file_mtime() -> None:
    assert MODULE._captured_at_from_race({}) is None
    assert MODULE._captured_at_from_race({"source_parsed_at": "not-a-time"}) is None
    assert MODULE._captured_at_from_race({"source_parsed_at": "2026-11-22T09:00:00"}) is None


def test_accepts_only_timezone_aware_rp_source_timestamp() -> None:
    assert MODULE._captured_at_from_race({"source_parsed_at": "2026-11-22T09:00:00Z"}) == datetime(
        2026, 11, 22, 9, 0, tzinfo=UTC
    )


def test_no_merged_cards_returns_complete_zero_coverage_shape(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(MODULE, "MERGED_DIR", tmp_path)

    assert MODULE.build_packets_for_date("2026-11-22", dry_run=True) == {
        "date": "2026-11-22",
        "total_runners": 0,
        "runners_with_spotlight": 0,
        "training_eligible": 0,
        "files": 0,
        "persist_status": "NOTHING_TO_PERSIST",
    }


class _Table:
    def __init__(self, fail: bool) -> None:
        self.fail, self.rows = fail, []

    def table(self, name):
        assert name == "rp_arrival_snapshot_facts"
        return self

    def upsert(self, batch, **kwargs):
        assert kwargs == {"on_conflict": "race_id,horse_id", "ignore_duplicates": True}
        self.batch = batch
        return self

    def execute(self):
        if self.fail:
            raise RuntimeError("boom")
        self.rows += self.batch


def _card(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(MODULE, "MERGED_DIR", tmp_path)
    monkeypatch.setattr(MODULE, "SNAPSHOT_DIR", tmp_path)
    card = {"venue": "Kempton", "races": {"13:00": {
        "race_id": "1", "race_info": {"source_parsed_at": "2026-12-27T07:00:00Z"},
        "horses": [{"horse_id": "9", "horse_name": "Test Horse",
                    "spotlight_comment": "Won over C&D last month."}]}}}
    (tmp_path / "racecard_KEM_2026-12-27.json").write_text(json.dumps(card))
    monkeypatch.setattr(sys, "argv", ["x", "--date", "2026-12-27"])


def test_client_uses_the_key_name_the_cloud_service_sets(monkeypatch) -> None:
    for name in ("SUPABASE_SERVICE_KEY", "SUPABASE_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://example.test")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "role-key")
    seen = []
    fake = types.SimpleNamespace(create_client=lambda url, key: seen.append((url, key)) or "client")
    monkeypatch.setitem(sys.modules, "supabase", fake)
    assert MODULE._load_supabase_client() == "client"
    assert seen == [("https://example.test", "role-key")]


def test_missing_client_fails_the_step(monkeypatch, tmp_path) -> None:
    _card(monkeypatch, tmp_path)
    monkeypatch.setattr(MODULE, "_load_supabase_client", lambda: None)
    assert MODULE.main() == 1


def test_failed_batch_fails_the_step(monkeypatch, tmp_path) -> None:
    _card(monkeypatch, tmp_path)
    monkeypatch.setattr(MODULE, "_load_supabase_client", lambda: _Table(fail=True))
    assert MODULE.main() == 1


def test_persisted_packets_pass(monkeypatch, tmp_path) -> None:
    _card(monkeypatch, tmp_path)
    table = _Table(fail=False)
    monkeypatch.setattr(MODULE, "_load_supabase_client", lambda: table)
    assert MODULE.main() == 0
    assert [r["horse_id"] for r in table.rows] == ["9"]
