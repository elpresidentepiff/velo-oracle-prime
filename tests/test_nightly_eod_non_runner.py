import json

import pytest

from scripts.ops import nightly_eod_learning_runner as nightly


@pytest.mark.parametrize(
    ("position", "flag", "expected"),
    [
        ("NR", False, "VOID"),
        ("WD", False, "VOID"),
        ("", True, "VOID"),
        ("", False, "UNKNOWN"),
        ("PU", False, "LOSS"),
        ("3", False, "LOSS"),
    ],
)
def test_exact_subject_settlement_precedes_loss_classification(position, flag, expected):
    top = {"horse_id": "7"}
    result = {
        "runners": [
            {"horse_id": "8", "position": "1"},
            {"horse_id": "7", "position": position, "non_runner": flag},
        ]
    }
    outcome, reason, _ = nightly._settled_top_outcome(top, result)
    assert outcome == expected
    assert (reason is None) == (expected == "LOSS")


def test_no_name_fallback_and_no_winner_guess():
    top = {"horse_id": "7", "horse": "Frozen Horse"}
    clash = {"runners": [{"horse_id": "8", "horse": "Frozen Horse", "position": "1"}]}
    assert nightly._settled_top_outcome(top, clash)[0] == "UNKNOWN"
    no_winner = {"runners": [{"horse_id": "7", "position": "2"}]}
    assert nightly._settled_top_outcome(top, no_winner)[0] == "UNKNOWN"


def _fixture(tmp_path, monkeypatch, council_status="READY"):
    from scripts.ops import build_canonical_model_scorecard
    from src.velo import verdict_loader

    monkeypatch.setattr(nightly, "ROOT", tmp_path)
    day, tag = "2026-12-13", "2026_12_13"
    monkeypatch.setattr(verdict_loader, "load_verdicts", lambda *_a, **_k: ([{
        "race_id": "932827", "top_rank_horse_id": "5424979", "generated_at": day + "T10:00:00Z",
    }], "race_id"))
    monkeypatch.setattr(build_canonical_model_scorecard, "_sb_get", lambda _: [{
        "race_id": "932827", "raw": {"race_time": day + "T13:00:00Z"},
    }])
    artifacts = {
        f"data/sigma_results/sigma_results_{tag}.json": {"sigma_status": "PASS"},
        f"data/council_runs/council_run_{day}.json": {
            "metadata": {"date": day},
            "council_status": council_status,
            "evidence_packet": {"metadata": {"council_status": council_status}},
            "council_verdict": "PASS_TO_LEARNING",
            "agent_responses": [{"agent": "AUDITOR", "labels": []}],
        },
        f"data/mission_control/{day}_mission_control.json": {"learning_gate_status": "OPEN"},
        f"data/velo_prime_verdicts_{tag}.json": [{"race_id": "932827", "top": {"horse_id": "5424979"}}],
        f"data/results/rp_results_{tag}.json": {
            "results": [
                {
                    "race_id": "932827",
                    "runners": [
                        {"horse_id": "3938008", "position": "1"},
                        {"horse_id": "5424979", "position": "NR"},
                    ],
                }
            ]
        },
    }
    for name, payload in artifacts.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload))
    return day


def test_non_runner_records_void_without_learning_permission(tmp_path, monkeypatch):
    day = _fixture(tmp_path, monkeypatch)
    runner = nightly.NightlyEODRunner(day, str(tmp_path / "shadow.json"), dry_run=True)
    assert runner.run() == "PASS"
    event = json.loads(runner.events_path.read_text())
    assert event["prediction_result"] == "VOID"
    assert event["learning_allowed"] is False
    assert event["failure_reason"] == "CONFIRMED_NON_RUNNER"
    assert runner.stats["losses"] == 0


def test_incomplete_council_blocks_even_with_pass_chair_and_open_mission_control(tmp_path, monkeypatch):
    day = _fixture(tmp_path, monkeypatch, council_status="EVIDENCE_INCOMPLETE")
    runner = nightly.NightlyEODRunner(day, str(tmp_path / "shadow.json"))
    assert runner.run() == "FAIL_GATE_BLOCKED"
    assert "EVIDENCE_INCOMPLETE" in runner.failures_path.read_text()
    assert not runner.events_path.exists()


def test_admitted_event_reruns_never_update_either_state(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    day = _fixture(tmp_path, monkeypatch)
    shadow = tmp_path / "shadow.json"
    live = tmp_path / "data" / "sentient_state.json"
    for p in (shadow, live):
        p.write_text('{"starting_state": true}')

    def forbid_adapter(*args, **kwargs):
        pytest.fail("Evidence-only scheduler instantiated an adapter")

    monkeypatch.setitem(sys.modules, "scripts.playbook_g_shadow_adapter", SimpleNamespace(
        PlaybookGShadowAdapter=forbid_adapter,
    ))
    monkeypatch.setitem(sys.modules, "scripts.playbook_g_live_adapter", SimpleNamespace(
        PlaybookGLiveAdapter=forbid_adapter,
    ))
    monkeypatch.setitem(sys.modules, "scripts.eod_result_study_layer", SimpleNamespace(
        EODStudyLayer=lambda _: SimpleNamespace(run=lambda: None),
    ))
    runner = nightly.NightlyEODRunner(day, str(shadow))
    payload = json.loads(runner.res_file.read_text())
    payload["results"][0]["runners"][1]["position"] = "2"
    runner.res_file.write_text(json.dumps(payload))
    prior_event = None
    for _ in range(2):
        runner = nightly.NightlyEODRunner(day, str(shadow))
        assert runner.run() == "PASS"
        event = json.loads(runner.events_path.read_text())
        assert event["learning_allowed"] is True
        assert event["prediction_result"] == "LOSS"
        assert event["learning_mode"] == "EVIDENCE_ONLY"
        if prior_event:
            assert event == prior_event
        prior_event = event
        status = json.loads(runner.status_path.read_text())
        assert status["learning_mode"] == "EVIDENCE_ONLY"
        assert status["engine_updates_applied_first_run"] == 0
        assert status["engine_updates_applied_duplicate_run"] == 0
        assert status["live_state_write_authorized"] is False
        assert live.read_text() == shadow.read_text() == '{"starting_state": true}'
