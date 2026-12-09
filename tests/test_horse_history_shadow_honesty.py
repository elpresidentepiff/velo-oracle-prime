"""The horse-history shadow lane must not be able to lie to the day report.

The lane is fail-soft by contract (exit 0, FAILED status in its dated JSON
artifact) so the morning run can continue.  2026-12-09: the wrapper counted
rc=0 as green, so the lane FAILED every day for a week while the day summary
showed a clean PASS.  These tests pin the two honesty contracts:

1. The raceday wrapper probes the lane's dated status artifact; a lane status
   other than OK/PASS flips the step to non-ok (non-critical: the day still
   continues, but the step is reported with its real status).
2. write_shadow_rows keeps the error detail on the __run__ status row so the
   system of record says WHY a lane failed.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

from scripts.ops import run_full_raceday as raceday
from app.services import horse_history_live as live


def _write_probe(path: Path, status: str, detail: str = "") -> None:
    path.write_text(json.dumps({"date": "2026-12-09", "status": status, "detail": detail}), encoding="utf-8")


def _age_file(path: Path, seconds: float) -> None:
    ts = time.time() - seconds
    os.utime(path, (ts, ts))


# ── _probe_lane_status ─────────────────────────────────────────────────────────

def test_probe_absent_artifact_is_unknown(tmp_path: Path) -> None:
    assert raceday._probe_lane_status(tmp_path / "nope.json", time.time()) == (None, None)


def test_probe_ignores_a_stale_artifact_from_an_earlier_attempt(tmp_path: Path) -> None:
    probe = tmp_path / "d.json"
    _write_probe(probe, "FAILED", "old attempt")
    _age_file(probe, 60)
    assert raceday._probe_lane_status(probe, time.time()) == (None, None)


def test_probe_reads_a_fresh_failed_status(tmp_path: Path) -> None:
    probe = tmp_path / "d.json"
    _write_probe(probe, "FAILED", "HTTPError: 500")
    status, detail = raceday._probe_lane_status(probe, time.time() - 1)
    assert status == "FAILED"
    assert "500" in (detail or "")


def test_probe_tolerates_a_malformed_artifact(tmp_path: Path) -> None:
    probe = tmp_path / "d.json"
    probe.write_text("not json {", encoding="utf-8")
    assert raceday._probe_lane_status(probe, time.time() - 1) == (None, None)


# ── run(): rc=0 no longer means a green step for probed lanes ──────────────────

def _run_step(tmp_path: Path, *, rc: int = 0, probe_status: str | None = None, stale: bool = False):
    probe = tmp_path / f"{time.time_ns()}.json"
    if probe_status is not None:
        _write_probe(probe, probe_status, "boom")
        if stale:
            _age_file(probe, 60)
    cmd = [sys.executable, "-c", "pass"] if rc == 0 else [sys.executable, "-c", "raise SystemExit(1)"]
    results: list[dict] = []
    ok = raceday.run("Test Step", cmd, critical=False, results=results, timeout=60,
                     status_probe=probe if probe_status is not None else None)
    return ok, results[0]


def test_rc0_with_failed_lane_is_reported_honestly(tmp_path: Path) -> None:
    ok, entry = _run_step(tmp_path, rc=0, probe_status="FAILED")
    assert ok is False
    assert entry["ok"] is False and entry["critical"] is False
    assert entry["lane_status"] == "FAILED"


def test_rc0_with_ok_lane_stays_green(tmp_path: Path) -> None:
    ok, entry = _run_step(tmp_path, rc=0, probe_status="OK")
    assert ok is True
    assert entry["ok"] is True and entry["lane_status"] == "OK"


def test_rc0_with_no_runners_lane_is_disclosed_not_green(tmp_path: Path) -> None:
    ok, entry = _run_step(tmp_path, rc=0, probe_status="NO_RUNNERS")
    assert ok is False
    assert entry["lane_status"] == "NO_RUNNERS"


def test_stale_failed_artifact_does_not_taint_a_new_green_step(tmp_path: Path) -> None:
    ok, entry = _run_step(tmp_path, rc=0, probe_status="FAILED", stale=True)
    assert ok is True
    assert entry["lane_status"] is None


def test_nonzero_rc_still_fails_without_a_probe(tmp_path: Path) -> None:
    ok, entry = _run_step(tmp_path, rc=1)
    assert ok is False
    assert entry["lane_status"] is None


# ── write_shadow_rows: the failure reason must reach the system of record ─────

def _shadow_write_env(monkeypatch: pytest.MonkeyPatch, *, with_detail_column: bool) -> dict:
    captured: dict = {}

    class _Resp:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {
                "definitions": {
                    "horse_history_shadow": {
                        "properties": {
                            "run_date": {}, "race_id": {}, "horse": {},
                            **({"detail": {}} if with_detail_column else {}),
                        }
                    }
                }
            }

    def fake_get(url: str, **kwargs):
        return _Resp()

    def fake_post(url: str, json=None, **kwargs):
        captured["url"] = url
        captured["rows"] = json
        return _Resp()

    monkeypatch.setattr("requests.get", fake_get)
    monkeypatch.setattr("requests.post", fake_post)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "service-key")
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    return captured


def test_failed_status_row_carries_detail_when_column_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _shadow_write_env(monkeypatch, with_detail_column=True)
    result = live.write_shadow_rows(
        "2026-12-09", "FAILED",
        [{"race_id": "1", "horse": "Some Horse", "prob": 0.5}],
        detail="HTTPError: 500 Server Error",
    )
    assert result == "WRITTEN"
    rows = captured["rows"]
    run_row = next(r for r in rows if r["horse"] == "__run__")
    assert run_row["status"] == "FAILED"
    assert run_row["detail"] == "HTTPError: 500 Server Error"
    runner_row = next(r for r in rows if r["horse"] == "Some Horse")
    assert "detail" not in runner_row


def test_write_succeeds_when_table_lacks_detail_column(monkeypatch: pytest.MonkeyPatch) -> None:
    """2026-12-09 regression: sending detail before the column exists made
    PostgREST reject the WHOLE post (WRITE_FAILED), hiding the status row."""
    captured = _shadow_write_env(monkeypatch, with_detail_column=False)
    result = live.write_shadow_rows(
        "2026-12-09", "FAILED",
        [{"race_id": "1", "horse": "Some Horse", "prob": 0.5}],
        detail="HTTPError: 500 Server Error",
    )
    assert result == "WRITTEN"
    assert all("detail" not in r for r in captured["rows"])
    run_row = next(r for r in captured["rows"] if r["horse"] == "__run__")
    assert run_row["status"] == "FAILED"
