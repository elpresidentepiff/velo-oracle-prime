"""S33 — the uncontrolled-exit harness must write observability and close the active run,
without ever masking the original exception (the caller re-raises)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "ops"))

from scripts.ops.stages import stage_unhandled_exception as stage
from scripts.ops.stages import stage_pipeline_run


def test_unhandled_exception_writes_observability_packet(monkeypatch: pytest.MonkeyPatch) -> None:
    import write_velo_run_observability as obs

    captured: dict = {}

    def fake_build(**kwargs):
        captured["packet"] = kwargs
        return {"ok": True}

    def fake_write(packet):
        captured["written"] = packet

    monkeypatch.setattr(obs, "build_observability_packet", fake_build)
    monkeypatch.setattr(obs, "write_observability_packet", fake_write)
    monkeypatch.delenv("_ACTIVE_PIPELINE_RUN_ID", raising=False)
    monkeypatch.delenv("RAILWAY_GIT_COMMIT_SHA", raising=False)
    monkeypatch.delenv("GIT_COMMIT_SHA", raising=False)

    stage.report_unhandled_exception(RuntimeError("boom"))

    packet = captured["packet"]
    assert packet["active_formula"] == "UNHANDLED_EXCEPTION"
    assert packet["persistence_status"] == "FAIL"
    assert packet["decision_tier_status"] == "EXCEPTION"
    assert packet["source_truth"] == "SOURCE_UNKNOWN_BLOCK"
    assert "RuntimeError" in packet["warnings"][0]
    assert captured["written"] is not None


def test_obs_write_failure_does_not_mask_or_stop(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    import write_velo_run_observability as obs

    def fake_build(**kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(obs, "build_observability_packet", fake_build)
    monkeypatch.setattr(obs, "write_observability_packet", lambda p: None)
    monkeypatch.delenv("_ACTIVE_PIPELINE_RUN_ID", raising=False)

    stage.report_unhandled_exception(ValueError("original"))  # must not raise

    out = capsys.readouterr().out
    assert "HARNESS WARN" in out


def test_active_pipeline_run_is_closed_as_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    import supabase

    from app.core import runtime_env

    captured: dict = {}

    class _FakeClient:
        pass

    monkeypatch.setattr(runtime_env, "resolve_supabase_url", lambda: "https://example.supabase.co")
    monkeypatch.setattr(runtime_env, "resolve_supabase_service_key", lambda: "key")
    monkeypatch.setattr(supabase, "create_client", lambda url, key: _FakeClient())
    monkeypatch.setattr(
        stage_pipeline_run, "_close_pipeline_run",
        lambda db, run_id, status, races, runners, error: captured.update(run_id=run_id, status=status, error=error),
    )
    monkeypatch.setenv("_ACTIVE_PIPELINE_RUN_ID", "run-abc")

    stage.report_unhandled_exception(KeyError("x"))

    assert captured == {"run_id": "run-abc", "status": "FAIL", "error": "'x'"}
