"""Hydrated Supabase verdict rows must carry the legacy ``top`` pick (2026-12-22)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ops"))

import sync_verdicts_from_supabase as sv  # noqa: E402


def _row(top_id="2", preds=None):
    preds = preds if preds is not None else [
        {"horse": "A", "horse_id": "1", "velo_prime_prob": 0.3},
        {"horse": "B", "horse_id": "2", "velo_prime_prob": 0.5},
    ]
    return {"race_id": "r1", "top_rank_horse_id": top_id, "full_analysis": {"predictions": preds}}


def test_top_matches_top_rank_horse_id_not_just_first():
    assert sv._legacy_top(_row("2"))["horse"] == "B"


def test_falls_back_to_first_prediction():
    assert sv._legacy_top(_row(None))["horse"] == "A"


def test_missing_or_malformed_analysis_gives_none():
    assert sv._legacy_top({"full_analysis": None}) is None
    assert sv._legacy_top({"full_analysis": {"predictions": []}}) is None
    assert sv._legacy_top({"full_analysis": {"predictions": "x"}}) is None


def test_archive_gets_top_and_keeps_existing_top(tmp_path, monkeypatch):
    kept = {"horse": "KEEP", "horse_id": "9"}
    rows = [_row("2"), {**_row("1"), "race_id": "r2", "top": kept}]
    monkeypatch.setattr(sv, "DATA", tmp_path)
    monkeypatch.setattr(sv, "_fetch_verdicts", lambda target: (rows, "race_id"))
    out = sv.sync_local_verdict_archive("2026-12-22")
    assert out["status"] == "LOCAL_HYDRATED"
    written = json.loads((tmp_path / "velo_prime_verdicts_2026_12_22.json").read_text())
    assert written[0]["top"]["horse"] == "B" and written[0]["full_analysis"]  # additive
    assert written[1]["top"] == kept
