"""The status report must never call an empty or mismatched run healthy."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from scripts.ops.pipeline_status import build_status, exit_code_for

NOW = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)


def _row(**overrides):
    row = {
        "id": "run-1",
        "status": "PASS",
        "run_state": "completed",
        "started_at": "2026-12-01T21:00:00Z",
        "finished_at": "2026-12-01T21:20:00Z",
        "races_processed": 39,
        "runners_processed": 392,
        "results_processed": 39,
        "commit_sha": "abc123",
        "trigger_source": "railway_cron",
        "environment": "production",
    }
    row.update(overrides)
    return row


def _status(scoring=None, sigma=None, **kwargs):
    return build_status(
        date="2026-12-01",
        scoring_rows=[_row()] if scoring is None else scoring,
        sigma_rows=[_row(service_name="velo-results-sigma")] if sigma is None else sigma,
        now=NOW,
        **kwargs,
    )


def test_both_pass_with_truth_is_pass() -> None:
    status = _status()

    assert status["overall_status"] == "PASS"
    assert status["alert_required"] is False
    assert status["flags"] == []
    assert exit_code_for(status) == 0


def test_sigma_pass_with_zero_results_is_degraded() -> None:
    status = _status(sigma=[_row(races_processed=39, results_processed=0)])

    assert status["overall_status"] == "DEGRADED"
    assert "SIGMA_FALSE_PASS_EMPTY_RUN" in status["flags"]
    assert exit_code_for(status) == 2


def test_scoring_pass_with_zero_runners_is_degraded() -> None:
    status = _status(scoring=[_row(runners_processed=0)])

    assert status["overall_status"] == "DEGRADED"
    assert "SCORING_FALSE_PASS_ZERO_RUNNERS" in status["flags"]


def test_missing_runner_count_is_not_treated_as_zero() -> None:
    row = _row()
    row.pop("runners_processed")

    status = _status(scoring=[row])

    assert status["overall_status"] == "PASS"
    assert "SCORING_FALSE_PASS_ZERO_RUNNERS" not in status["flags"]


def test_mismatched_commits_are_degraded() -> None:
    status = _status(sigma=[_row(commit_sha="def456")])

    assert status["overall_status"] == "DEGRADED"
    assert "COMMIT_SHA_MISMATCH" in status["flags"]


def test_status_commit_must_be_one_of_the_deployed_commits() -> None:
    status = _status(code_commit="fedcba")

    assert status["overall_status"] == "DEGRADED"
    assert "STATUS_CODE_COMMIT_NOT_DEPLOYED" in status["flags"]


def test_a_running_run_older_than_two_hours_is_stalled_not_healthy() -> None:
    stale = (NOW - timedelta(hours=3)).isoformat()
    status = _status(scoring=[_row(status=None, run_state="running", started_at=stale, finished_at=None)])

    assert status["overall_status"] == "DEGRADED"
    assert "SCORING_RUN_STALLED" in status["flags"]
    assert status["alert_required"] is True


def test_a_failed_run_is_fail() -> None:
    status = _status(sigma=[_row(status="FAIL", error_message="ZERO_EVALUATED_RUNNERS")])

    assert status["overall_status"] == "FAIL"
    assert status["sigma"]["error_message"] == "ZERO_EVALUATED_RUNNERS"
    assert exit_code_for(status) == 2


def test_no_rows_is_unknown_not_pass() -> None:
    status = _status(scoring=[], sigma=[])

    assert status["overall_status"] == "UNKNOWN"
    assert status["alert_required"] is True
    assert exit_code_for(status) == 3
