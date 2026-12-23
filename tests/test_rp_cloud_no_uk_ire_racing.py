"""A day with no UK/IRE racing is a clean no-op, not a crashed cron (2026-12-23).

On 2026-12-23 FormFav, Racing Post's own index, irishracing.com and Sporting Life all listed no UK or
Irish racing (24 and 25 Dec are the same). The FormFav gate correctly reported 0 races, and the 07:00
cron then ended in an error. The gate stays mandatory on a racing day: the only new exit-0 path is
positive proof from Racing Post's own index that it lists zero UK/IRE racecards.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

import scripts.ops.rp_cloud_raceday as raceday
from scripts.ops.rp_cloud_raceday import StepFailed

DATE = "2026-12-23"
GATE = "FormFav readiness gate"
BUILD = "build UK/IRE race URL list"
SCORE = "canonical FormFav-first parse/score/persist"


def _list_path(root: Path) -> Path:
    return root / "data" / "racing_post_url_lists" / f"rp_racecards_{DATE}.txt"


def _setup(monkeypatch, tmp_path: Path, *, gate_exit: int, list_text: str | None, index_error: str | None = None):
    """Run raceday.main() with every step recorded. ``list_text`` is what the URL-list builder
    writes (None = the builder wrote nothing)."""
    calls: list[str] = []

    def fake_run(label, command, env=None, timeout=None):
        calls.append(label)
        if label == GATE and gate_exit:
            raise StepFailed(f"{label} failed with exit code {gate_exit}", gate_exit)
        if label == BUILD and list_text is not None:
            path = _list_path(tmp_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(list_text, encoding="utf-8")

    def fake_index(date_str):
        calls.append("index capture")
        if index_error:
            raise RuntimeError(index_error)

    monkeypatch.setattr(raceday, "ROOT", tmp_path)
    monkeypatch.setattr(raceday, "_run", fake_run)
    monkeypatch.setattr(raceday, "_capture_index_and_tomorrow", fake_index)
    monkeypatch.setattr(sys, "argv", ["rp_cloud_raceday.py", "--date", DATE])
    for name in ("RAILWAY_SERVICE_NAME", "VELO_AUTHORISED_RESCORE_REASON"):
        monkeypatch.delenv(name, raising=False)
    return calls


def test_no_racing_day_is_a_clean_exit_zero(monkeypatch, tmp_path, capsys) -> None:
    calls = _setup(monkeypatch, tmp_path, gate_exit=2, list_text="")
    assert raceday.main() == 0
    assert calls == [GATE, "index capture", BUILD]
    assert SCORE not in calls and "capture UK/IRE race pages" not in calls  # nothing is captured or scored
    assert "NO_UK_IRE_RACING" in capsys.readouterr().out


def test_a_racing_day_with_formfav_not_ready_still_fails_closed(monkeypatch, tmp_path) -> None:
    calls = _setup(monkeypatch, tmp_path, gate_exit=2, list_text="https://www.racingpost.com/racecards/1/x/2026-12-23/1\n")
    with pytest.raises(StepFailed) as caught:
        raceday.main()
    assert caught.value.returncode == 2
    assert SCORE not in calls


def test_a_gate_failure_other_than_not_ready_never_probes_racing_post(monkeypatch, tmp_path) -> None:
    calls = _setup(monkeypatch, tmp_path, gate_exit=1, list_text="")
    with pytest.raises(StepFailed) as caught:
        raceday.main()
    assert caught.value.returncode == 1
    assert "index capture" not in calls


def test_a_failed_index_capture_keeps_the_gate_failure(monkeypatch, tmp_path) -> None:
    calls = _setup(monkeypatch, tmp_path, gate_exit=2, list_text="", index_error="Racing Post cloud login failed")
    with pytest.raises(StepFailed) as caught:
        raceday.main()
    assert caught.value.returncode == 2
    assert isinstance(caught.value.__cause__, RuntimeError)
    assert SCORE not in calls


def test_a_url_list_the_builder_never_wrote_is_not_proof_of_no_racing(monkeypatch, tmp_path) -> None:
    # An empty file from an earlier run must not be mistaken for today's answer.
    _list_path(tmp_path).parent.mkdir(parents=True)
    _list_path(tmp_path).write_text("", encoding="utf-8")
    calls = _setup(monkeypatch, tmp_path, gate_exit=2, list_text=None)
    with pytest.raises(StepFailed):
        raceday.main()
    assert SCORE not in calls


def test_a_stale_non_empty_list_cannot_block_the_no_racing_exit(monkeypatch, tmp_path) -> None:
    _list_path(tmp_path).parent.mkdir(parents=True)
    _list_path(tmp_path).write_text("https://example.invalid/stale\n", encoding="utf-8")
    _setup(monkeypatch, tmp_path, gate_exit=2, list_text="")
    assert raceday.main() == 0


def test_when_the_gate_passes_nothing_changes(monkeypatch, tmp_path) -> None:
    calls = _setup(monkeypatch, tmp_path, gate_exit=0, list_text="https://www.racingpost.com/racecards/1/x/2026-12-23/1\n")
    assert raceday.main() == 0
    assert calls[0] == GATE
    assert calls.index("index capture") < calls.index(BUILD) < calls.index("capture UK/IRE race pages") < calls.index(SCORE)


def test_run_reports_the_exit_code_on_the_exception(monkeypatch) -> None:
    monkeypatch.setattr(raceday, "run_bounded", lambda *a, **k: 2)
    with pytest.raises(StepFailed) as caught:
        raceday._run("x", ["true"])
    assert caught.value.returncode == 2
    assert isinstance(caught.value, RuntimeError)  # every existing handler still catches it
