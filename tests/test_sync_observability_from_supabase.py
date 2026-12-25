"""Hydration of Railway-written run-observability packets (2026-12-22 fix)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ops"))

import sync_observability_from_supabase as sync  # noqa: E402

DATE = "2026-12-22"
NAME = "velo_run_observability_2026_12_22_3fdfb348.json"
PACKET = {"source_truth": "RP_MERGED_CLEAN", "timestamp": "2026-12-22T07:11:11+00:00", "run_id": "3fdfb348"}


def _rows(*rows):
    return lambda date: list(rows)


def test_writes_missing_packet_and_mission_control_reads_it(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "fetch_packets", _rows({"source_path": f"data/{NAME}", "payload": PACKET}))
    out = sync.hydrate_observability(DATE, tmp_path)
    assert out["status"] == "LOCAL_HYDRATED" and out["written"] == [NAME]
    assert json.loads((tmp_path / NAME).read_text()) == PACKET

    import update_mission_control as mc  # the consumer that returned UNKNOWN

    assert mc._read_observability_source_truth(DATE, tmp_path) == "RP_MERGED_CLEAN"


def test_idempotent_second_run_is_already_local(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "fetch_packets", _rows({"source_path": NAME, "payload": PACKET}))
    sync.hydrate_observability(DATE, tmp_path)
    again = sync.hydrate_observability(DATE, tmp_path)
    assert again["status"] == "ALREADY_LOCAL" and again["written"] == []


def test_never_overwrites_a_differing_local_packet(tmp_path, monkeypatch):
    (tmp_path / NAME).write_text(json.dumps({"source_truth": "LOCAL_JSON_FALLBACK"}))
    monkeypatch.setattr(sync, "fetch_packets", _rows({"source_path": NAME, "payload": PACKET}))
    out = sync.hydrate_observability(DATE, tmp_path)
    assert out["conflicts_left_untouched"] == [NAME]
    assert out["status"] == "NO_USABLE_PACKET"
    assert json.loads((tmp_path / NAME).read_text())["source_truth"] == "LOCAL_JSON_FALLBACK"


def test_rejects_traversal_and_foreign_names(tmp_path, monkeypatch):
    bad = [
        {"source_path": "../../evil.json", "payload": PACKET},
        {"source_path": "data/velo_run_observability_2026_12_21_abc123.json", "payload": PACKET},  # wrong date
    ]
    monkeypatch.setattr(sync, "fetch_packets", _rows(*bad))
    out = sync.hydrate_observability(DATE, tmp_path)
    assert out["status"] == "NO_USABLE_PACKET" and len(out["skipped_invalid"]) == 2
    assert list(tmp_path.iterdir()) == []


def test_no_durable_packet(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "fetch_packets", _rows())
    assert sync.hydrate_observability(DATE, tmp_path)["status"] == "NO_DURABLE_OBSERVABILITY_PACKET"
