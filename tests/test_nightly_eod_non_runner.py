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


def test_non_runner_records_void_without_learning_permission(tmp_path, monkeypatch):
    from src.velo.council import agents

    monkeypatch.setattr(nightly, "ROOT", tmp_path)
    monkeypatch.setattr(agents, "learning_disposition", lambda _: {"allowed": True, "disposition": "CLEAN"})
    day, tag = "2026-12-13", "2026_12_13"
    artifacts = {
        f"data/sigma_results/sigma_results_{tag}.json": {"sigma_status": "PASS"},
        f"data/council_runs/council_run_{day}.json": {"council_verdict": "PASS_TO_LEARNING"},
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
    runner = nightly.NightlyEODRunner(day, str(tmp_path / "shadow.json"), dry_run=True)
    monkeypatch.setattr(runner, "_finalize", lambda status: status)
    assert runner.run() == "PASS"
    event = json.loads(runner.events_path.read_text())
    assert event["prediction_result"] == "VOID"
    assert event["learning_allowed"] is False
    assert event["failure_reason"] == "CONFIRMED_NON_RUNNER"
    assert runner.stats["losses"] == 0
