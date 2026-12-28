"""The morning orchestrator must stage dashboard_daily_predictions_{date}.json.

velo_integrity_check requires that file every morning, but until 2026-12-23 no
orchestrator produced it (it only appeared when someone ran the publisher by
hand). These checks read the orchestrator source, so they run without a
browser, Supabase or a real race day.
"""
from __future__ import annotations

import re
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "scripts" / "ops" / "run_full_raceday.py").read_text(
    encoding="utf-8"
)
STEP = "Dashboard daily predictions staging (local JSON)"


def _step_call() -> str:
    start = SRC.index(f'run("{STEP}"')
    return SRC[start : SRC.index("results=results)", start) + len("results=results)")]


def test_step_is_wired_with_the_publisher_and_the_run_date():
    call = _step_call()
    assert "publish_daily_predictions_to_dashboard.py" in call
    assert '"--date", date' in call


def test_step_is_non_critical_so_a_publisher_failure_cannot_abort_the_morning_run():
    assert "critical=False" in _step_call()


def test_step_runs_before_the_artifact_persist():
    persist = SRC.index('run("Persist dashboard report artifacts (Supabase)"')
    assert SRC.index(f'run("{STEP}"') < persist


def test_publisher_script_exists_and_does_not_write_to_supabase():
    pub = (
        Path(__file__).resolve().parents[1]
        / "scripts"
        / "ops"
        / "publish_daily_predictions_to_dashboard.py"
    ).read_text(encoding="utf-8")
    assert not re.search(r"method\s*=\s*[\"'](POST|PATCH|PUT|DELETE)[\"']|\.upsert\(|requests\.post", pub)
