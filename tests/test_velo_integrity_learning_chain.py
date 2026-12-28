"""Learning is critical: the EOD integrity check must read the learning chain by content (2026-12-22)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ops"))

import velo_integrity_check as vic  # noqa: E402

DATE, D = "2026-12-22", "2026_12_22"


def _w(root: Path, rel: str, obj) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj) if not isinstance(obj, str) else obj, encoding="utf-8")


def _healthy(root: Path) -> None:
    _w(root, f"data/velo_run_observability_{D}_abc123.json", {"source_truth": "RP_MERGED_CLEAN"})
    _w(root, f"data/reports/old_velo_role_evaluation_{D}.json", {"role_metrics": {"WIN": {"evaluated": 22}, "LONGSHOT": {"evaluated": 21}}})
    _w(root, f"data/council_runs/council_run_{DATE}.json", {"council_status": "READY", "council_verdict": "PASS_TO_LEARNING"})
    _w(root, f"data/mission_control/{DATE}_mission_control.json", {"date": DATE, "learning_gate_status": "OPEN", "source_truth": "RP_MERGED_CLEAN", "gate_reasons": []})
    _w(root, f"data/nightly_eod_learning_status_{D}.json", {"verdict": "PASS", "matched_races": 22, "prediction_count": 22, "data_error_rate": 0.0})


def _chain(tmp_path, monkeypatch):
    monkeypatch.setattr(vic, "ROOT", tmp_path)
    return {c["label"]: c for c in vic.learning_chain(DATE)}


def test_healthy_night_passes_every_check(tmp_path, monkeypatch):
    _healthy(tmp_path)
    assert all(c["ok"] for c in _chain(tmp_path, monkeypatch).values())


def test_missing_packet_is_a_failure(tmp_path, monkeypatch):
    _healthy(tmp_path)
    next(tmp_path.glob("data/velo_run_observability_*.json")).unlink()
    assert not _chain(tmp_path, monkeypatch)["Observability packet (source truth)"]["ok"]


def test_blocked_gate_is_a_failure_and_says_why(tmp_path, monkeypatch):
    _healthy(tmp_path)
    _w(tmp_path, f"data/mission_control/{DATE}_mission_control.json", {"date": DATE, "learning_gate_status": "BLOCKED", "source_truth": "UNKNOWN",
                                                       "gate_reasons": ["GATE_COUNCIL_EVIDENCE_INCOMPLETE"]})
    c = _chain(tmp_path, monkeypatch)["Learning gate open (council + Mission Control)"]
    assert not c["ok"] and "GATE_COUNCIL_EVIDENCE_INCOMPLETE" in c["detail"] and "UNKNOWN" in c["detail"]


def test_mission_control_for_another_date_does_not_count(tmp_path, monkeypatch):
    _healthy(tmp_path)
    (tmp_path / f"data/mission_control/{DATE}_mission_control.json").unlink()
    _w(tmp_path, "data/mission_control/latest.json", {"date": "2026-12-21", "learning_gate_status": "OPEN"})
    assert not _chain(tmp_path, monkeypatch)["Learning gate open (council + Mission Control)"]["ok"]


def test_historical_date_uses_its_dated_mission_control_not_latest(tmp_path, monkeypatch):
    _healthy(tmp_path)  # dated file for DATE is OPEN
    _w(tmp_path, "data/mission_control/latest.json", {"date": "2026-12-25", "learning_gate_status": "BLOCKED"})
    assert _chain(tmp_path, monkeypatch)["Learning gate open (council + Mission Control)"]["ok"]


def test_existing_but_failed_runner_status_is_a_failure(tmp_path, monkeypatch):
    _healthy(tmp_path)
    _w(tmp_path, f"data/nightly_eod_learning_status_{D}.json", {"verdict": "FAIL", "data_error_rate": 1.0})
    assert not _chain(tmp_path, monkeypatch)["Nightly learning runner verdict"]["ok"]


def test_zero_role_picks_evaluated_is_a_failure(tmp_path, monkeypatch):
    _healthy(tmp_path)
    _w(tmp_path, f"data/reports/old_velo_role_evaluation_{D}.json", {"role_metrics": {"WIN": {"evaluated": 0}}})
    assert not _chain(tmp_path, monkeypatch)["Old VELO role evaluation joined to results"]["ok"]


def test_eod_mode_includes_chain_and_morning_mode_does_not(tmp_path, monkeypatch):
    monkeypatch.setattr(vic, "ROOT", tmp_path)
    eod = vic.check(DATE, "eod")
    assert any(c["label"] == "Nightly learning runner verdict" for c in eod["checks"])
    assert not any("Nightly learning" in c["label"] for c in vic.check(DATE, "morning")["checks"])


def test_manifest_lists_present_and_missing_artifacts(tmp_path):
    _healthy(tmp_path)
    md = vic.write_manifest(DATE, [{"label": "x", "ok": False, "detail": "why"}], root=tmp_path)
    text = md.read_text()
    assert f"data/nightly_eod_learning_status_{D}.json" in text and "MISSING_ARTIFACT" in text and "**FAIL**" in text
    ev = next(a for a in json.loads((tmp_path / f"data/reports/eod_manifest_{D}.json").read_text())["artifacts"]
              if a["what"].startswith("Old VELO role evaluation"))
    assert ev["status"] == "OK"


def _run_main(monkeypatch, tmp_path, *extra):
    monkeypatch.setattr(vic, "ROOT", tmp_path)
    sent: list[str] = []
    monkeypatch.setattr(vic, "_telegram", lambda text: sent.append(text) or True)
    monkeypatch.setattr(sys, "argv", ["x", "--date", DATE, "--mode", "eod", *extra])
    with pytest.raises(SystemExit) as exc:
        vic.main()
    return exc.value.code, sent


def test_failure_exits_1_and_sends_exactly_one_alert(tmp_path, monkeypatch, capsys):
    code, sent = _run_main(monkeypatch, tmp_path)
    out = capsys.readouterr().out
    assert code == 1 and len(sent) == 1
    assert "FAILED: Nightly learning runner verdict" in sent[0] and out.count("[VELO INTEGRITY FAIL]") == 1


def test_no_telegram_flag_exits_1_and_sends_nothing(tmp_path, monkeypatch, capsys):
    code, sent = _run_main(monkeypatch, tmp_path, "--no-telegram")
    assert code == 1 and sent == [] and "FAILED:" in capsys.readouterr().out


def test_healthy_night_exits_0_sends_nothing_prints_pass_once(tmp_path, monkeypatch, capsys):
    for name in ("canonical_model_scorecard", "canonical_learning_events"):
        _w(tmp_path, f"data/reports/{name}_{D}.csv", "x" * 200)
    _w(tmp_path, f"data/reports/run_full_raceday_eod_{D}.json", {"pad": "x" * 200})
    _healthy(tmp_path)
    code, sent = _run_main(monkeypatch, tmp_path)
    out = capsys.readouterr().out
    assert code == 0 and sent == [] and out.count("ALL PASS") == 1


def test_eod_exit_code_goes_red_when_integrity_fails():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.ops.run_full_raceday_eod import eod_exit_code

    ok = [{"ok": True, "critical": True}, {"ok": False, "critical": False}]  # non-critical learning step failed
    assert eod_exit_code(ok, 0) == 0
    assert eod_exit_code(ok, 1) == 1                                        # ...but the integrity check says learning did not pass
    assert eod_exit_code([{"ok": False, "critical": True}], 0) == 1         # critical step failure still fails
