"""Exercise read-only exit boundaries without credentials or production I/O."""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts.ops import run_prime_today
from scripts.ops.stages import stage_step7_exit
from scripts.ops.stages.stage_step4_persist import run_step4_persist

DAY = "2026-12-14"
RACE = {"race_id": "rp-test", "runners": [{"horse_id": "test-horse"}]}
SCORED = [(RACE, [{"horse_id": "test-horse"}], "C", [])]


def test_step4_counts_logical_success_without_calling_writer():
    writer = Mock()
    gate = Mock()
    timer = Mock()
    result = run_step4_persist(SCORED, False, "test", gate, timer, writer)
    assert result == (1, 0, {"rp-test": True})
    writer.assert_not_called()
    gate.assert_called_once_with("persist", "COMPLETED", races=1)


def _exit_args(*, dry_run):
    return dict(
        scored=SCORED,
        raw_races=[RACE],
        races_with_runners=[RACE],
        normalized=[RACE],
        persist_ok=1,
        persist_fail=0,
        score_errors=[],
        persist_map={"rp-test": True},
        flatline_summary={},
        source_truth_result=SimpleNamespace(degraded=False),
        source_truth_warnings=[],
        canonical_source="RP_MERGED_CLEAN",
        persistence_enabled=not dry_run,
        notify_enabled=False,
        date_str=DAY,
        date_tag="2026_12_14",
        display_date="14 Dec 2026",
        racecard_source="rp_merged",
        commit_sha="test",
        db=object(),
        run_id="existing-run-do-not-touch",
        tg=Mock(),
        close_pipeline_run=Mock(),
        emit_daily_truth_packet=Mock(),
        build_obs_packet=Mock(),
        write_obs_packet=Mock(),
    )


@pytest.mark.parametrize("state", ["pass", "empty", "partial"])
def test_dry_exit_never_writes_publishes_or_notifies(monkeypatch, state):
    process = Mock(return_value=SimpleNamespace(returncode=0, stdout="", stderr=""))
    publish = Mock(return_value={})
    monkeypatch.setattr(stage_step7_exit.subprocess, "run", process)
    monkeypatch.setitem(sys.modules, "publish_daily_predictions_to_dashboard", SimpleNamespace(publish=publish))
    args = _exit_args(dry_run=True)
    if state == "empty":
        args.update(scored=[], normalized=[], persist_ok=0)
    elif state == "partial":
        args.update(persist_fail=1)
    result = stage_step7_exit.run_step7_counts_and_exit(**args)
    assert result.status == ("PASS" if state == "pass" else "FAIL")
    assert result.persist_ok == 0
    assert not result.persistence_enabled and not result.notifications_enabled
    for call in (
        process,
        publish,
        args["tg"],
        args["close_pipeline_run"],
        args["emit_daily_truth_packet"],
        args["build_obs_packet"],
        args["write_obs_packet"],
    ):
        call.assert_not_called()


def test_standard_pass_still_publishes(monkeypatch):
    process = Mock(return_value=SimpleNamespace(returncode=0, stdout="", stderr=""))
    publish = Mock(return_value={})
    monkeypatch.setattr(stage_step7_exit.subprocess, "run", process)
    monkeypatch.setitem(sys.modules, "publish_daily_predictions_to_dashboard", SimpleNamespace(publish=publish))
    args = _exit_args(dry_run=False)
    result = stage_step7_exit.run_step7_counts_and_exit(**args)
    assert result.status == "PASS" and result.persist_ok == 1
    assert process.call_count == 2
    assert all("--execute" in call.args[0] for call in process.call_args_list)
    publish.assert_called_once_with(DAY)
    args["close_pipeline_run"].assert_called_once()
    args["emit_daily_truth_packet"].assert_called_once()
    args["write_obs_packet"].assert_called_once()


def test_cli_dry_run_skips_durable_and_local_outputs(monkeypatch, tmp_path):
    from app.services import velo_prime_service
    from src.velo import rich_context_shadow_store, runner_snapshot_store

    monkeypatch.setattr(sys, "argv", ["run_prime_today.py", "--date", DAY, "--dry-run", "--verdicts-only"])
    monkeypatch.setattr(run_prime_today, "ROOT", tmp_path)
    monkeypatch.setattr(run_prime_today, "_bootstrap_runtime", Mock())
    monkeypatch.setattr(run_prime_today, "run_preflight_gate", Mock())
    monkeypatch.setattr(run_prime_today, "run_scoring_readiness_gate", Mock(return_value=(True, True)))
    monkeypatch.setattr(run_prime_today, "load_racecards", Mock(return_value=([RACE], "rp_merged")))
    monkeypatch.setattr(run_prime_today, "run_racecard_completeness_gate", Mock())
    monkeypatch.setattr(run_prime_today, "run_normalize_races", Mock(return_value=[RACE]))
    monkeypatch.setattr(
        run_prime_today, "run_db_init", Mock(return_value={"db": None, "run_id": None, "run_open": None})
    )
    monkeypatch.setattr(
        run_prime_today,
        "run_source_truth_gate",
        Mock(
            return_value=dict(
                commit_sha="test",
                snapshot_run_id="test",
                canonical_source="RP_MERGED_CLEAN",
                source_truth_result=SimpleNamespace(degraded=False),
                source_truth_warnings=[],
                notify_enabled=False,
            )
        ),
    )
    monkeypatch.setattr(
        run_prime_today,
        "run_prime_scoring_loop",
        Mock(
            return_value=dict(
                scored=SCORED,
                score_errors=[],
                _race_timings=[],
                _spotlight_total=0,
                _rich_context_comment_eligible_total=1,
                _pdf_intel_attached_total=0,
                _flatlines=[],
                _rich_context_packets=[{"input_hash": "test"}],
                _rich_context_scores={},
                _rich_context_artifact=None,
                pdf_intel_cache={},
            )
        ),
    )
    monkeypatch.setattr(run_prime_today, "run_handicapper_agent", Mock())
    monkeypatch.setattr(run_prime_today, "run_flatline_summary", Mock(return_value={}))
    monkeypatch.setattr(run_prime_today, "run_governed_card_summary", Mock(return_value=0))
    monkeypatch.setattr(run_prime_today, "run_feature_degradation_gate", Mock(return_value=([], "")))
    watched = (
        (run_prime_today, "run_step5_telegram"),
        (run_prime_today, "run_step6_backup_and_timing"),
        (run_prime_today, "_write_obs_packet"),
        (run_prime_today, "_close_pipeline_run"),
        (run_prime_today, "_emit_daily_truth_packet"),
        (velo_prime_service, "persist_race_predictions"),
        (rich_context_shadow_store, "write_local_jsonl"),
        (rich_context_shadow_store, "persist_supabase_rows"),
        (runner_snapshot_store, "write_runner_snapshots"),
    )
    for module, name in watched:
        monkeypatch.setattr(module, name, Mock())
    result = run_prime_today.main()
    assert (result.status, result.races_scored, result.persist_ok) == ("PASS", 1, 0)
    for module, name in watched:
        getattr(module, name).assert_not_called()
    assert not list(tmp_path.iterdir())


def test_blocked_dry_run_cannot_overwrite_observability(monkeypatch):
    import runtime_truth_support
    import write_velo_run_observability

    from scripts.ops.stages.stage_source_truth_gate import run_source_truth_gate

    monkeypatch.setattr(runtime_truth_support, "get_commit_sha", lambda: "test")
    writer = Mock()
    monkeypatch.setattr(write_velo_run_observability, "write_observability_packet", writer)
    result = run_source_truth_gate([RACE], "unverified-test-source", DAY, "2026_12_14", False, False)
    assert result.status == "BLOCKED"
    writer.assert_not_called()


def test_scoring_keeps_rpd_and_midprice_off_disk_in_dry_run(monkeypatch, tmp_path):
    import sqlite3

    from scripts.ops.stages import stage_prime_scoring_loop as stage
    from src.velo import midprice_hunter

    connect = sqlite3.connect
    targets = []

    def memory_only(target, *args, **kwargs):
        targets.append(target)
        assert target == ":memory:"
        return connect(target, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", memory_only)
    append = Mock()
    monkeypatch.setattr(midprice_hunter, "append_to_ledger", append)
    monkeypatch.setattr(stage, "SentientLoopbackEngine", Mock())
    monkeypatch.setattr(stage, "_load_rich_context_artifact", lambda: None)
    monkeypatch.setattr(stage, "_fetch_race_rpdc", lambda _: {})
    monkeypatch.setattr(stage, "_get_day_rpdc_name_map", lambda _: {})
    race = {**RACE, "course": "Test", "runners": [{"horse_id": "test-horse", "horse_name": "Test Horse"}]}
    monkeypatch.setattr(
        stage,
        "score_race_velo_prime",
        lambda *a, **k: [
            {"horse": "Test Horse", "horse_id": "test-horse", "velo_prime_prob": 0.5, "sp_dec": 3.0},
        ],
    )
    scored = stage.run_prime_scoring_loop(
        [race],
        DAY,
        "2026_12_14",
        "rp_merged",
        tmp_path,
        None,
        False,
        Mock(),
        "test",
        {},
        {},
    )
    assert targets == [":memory:"]
    assert not scored["score_errors"]
    assert scored["scored"][0][1][0]["midprice_shadow_action"]
    append.assert_not_called()
    assert not list(tmp_path.iterdir())
