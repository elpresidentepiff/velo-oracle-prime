import json
from types import SimpleNamespace

import pytest

from scripts.ops import rp_cloud_eod, run_full_raceday_eod
from src.velo.council import agents
from src.velo.council.council_orchestrator import CouncilOrchestrator

DAY = "2026-12-15"


def _orchestrator(tmp_path):
    council = CouncilOrchestrator(DAY, tmp_path)
    council.agents = [
        SimpleNamespace(name="PRIME CHAIR", run=lambda _: {
            "agent": "PRIME CHAIR", "response": "Advisory pass",
            "labels": [], "council_verdict": "PASS_TO_LEARNING",
        }),
    ]
    return council


def _evidence(tmp_path, vp30):
    p = tmp_path / "data" / f"vp30_operator_card_{DAY}.md"
    p.parent.mkdir()
    p.write_text(vp30, encoding="utf-8")
    truth = tmp_path / "docs/current/ONE_TRUTH.md"
    truth.parent.mkdir(parents=True)
    truth.write_text("# Fixture truth", encoding="utf-8")


def test_council_creates_report_destination_and_commits_ready_last(tmp_path):
    _evidence(tmp_path, "# Dated card")
    council = _orchestrator(tmp_path)
    result = council.run_council()
    assert (tmp_path / f"data/council_reports/velo_council_report_{DAY}.md").is_file()
    stored = json.loads(council._run_path.read_text(encoding="utf-8"))
    assert stored["council_status"] == result["council_status"] == "READY"
    assert agents.council_run_learning_disposition(stored, DAY)["allowed"]


@pytest.mark.parametrize("card,failed", [("", False), ("subprocess traceback", True)])
def test_council_replaces_advisory_pass_with_incomplete(tmp_path, card, failed):
    _evidence(tmp_path, card)
    result = _orchestrator(tmp_path).run_council(vp30_generation_failed=failed)
    assert result["chair_recommendation"] == "PASS_TO_LEARNING"
    assert result["council_verdict"] == "EVIDENCE_INCOMPLETE"
    assert not agents.council_run_learning_disposition(result, DAY)["allowed"]


def test_failed_report_write_cannot_leave_a_previous_ready_run_in_force(tmp_path):
    _evidence(tmp_path, "# Dated card")
    _orchestrator(tmp_path).run_council()
    p = tmp_path / f"data/council_reports/velo_council_report_{DAY}.md"
    p.unlink()
    p.mkdir()
    fresh = _orchestrator(tmp_path)
    with pytest.raises(RuntimeError, match="Council failed to write .*council_reports"):
        fresh.run_council()
    stored = json.loads(fresh._run_path.read_text(encoding="utf-8"))
    assert stored["council_status"] == "PENDING"
    assert not agents.council_run_learning_disposition(stored, DAY)["allowed"]


@pytest.mark.parametrize("day", ["2026-12-13", "2026-12-14"])
def test_explicit_eod_holds_are_checked_before_any_browser_or_pipeline_step(monkeypatch, day):
    import sys

    def forbidden(*a, **k):
        pytest.fail("replay-hold date reached capture or an EOD subprocess")

    monkeypatch.setattr(rp_cloud_eod, "_login", forbidden)
    monkeypatch.setattr(run_full_raceday_eod, "run", forbidden)
    monkeypatch.setattr(sys, "argv", ["eod", "--date", day, "--execute"])
    assert rp_cloud_eod.main() == run_full_raceday_eod.main() == 1


def test_eod_catch_up_leaves_both_held_dates_alone():
    rows = [
        {"day": day, "uk_verdict_races": 3, "uk_sigma_rows": 0}
        for day in ("2026-12-12", "2026-12-13", "2026-12-14")
    ]
    assert rp_cloud_eod.select_catch_up_days(rows, DAY, 14) == ["2026-12-12"]
