from pathlib import Path

import pytest

from scripts.ops.run_results_sigma import _absent_sigma_subject
from src.velo.council.evidence_packet import _forbidden_term_is_live_usage
from src.velo.learning.preoff_truth import TRUTH_VERSION, governed_performance_row, preoff_block


@pytest.mark.parametrize(("scored", "off", "actual", "expected"), [
    ("2026-12-17T17:59:59Z", "2026-12-17T18:00:00Z", None, None),
    ("2026-12-17T18:00:00Z", "2026-12-17T18:00:00Z", None, "PREDICTION_NOT_STRICTLY_PRE_OFF"),
    ("2026-12-17T18:00:01Z", "2026-12-17T18:00:00Z", "2026-12-17T18:07:00Z", "PREDICTION_NOT_STRICTLY_PRE_OFF"),
    ("2026-12-17T17:57:00Z", "2026-12-17T18:00:00Z", "2026-12-17T17:56:59Z", "PREDICTION_NOT_STRICTLY_PRE_OFF"),
    ("2026-12-17T17:00:00", "2026-12-17T18:00:00Z", None, "PREDICTION_TIMESTAMP_UNVERIFIED"),
    ("2026-12-17T17:00:00Z", "2026-12-18T18:00:00Z", None, "RACE_OFF_TIMESTAMP_UNVERIFIED"),
    ("2026-12-17T17:00:00Z", None, None, "RACE_OFF_TIMESTAMP_UNVERIFIED"),
])
def test_preoff_is_strict_and_fails_closed(scored, off, actual, expected):
    assert preoff_block("2026-12-17", scored, off, actual) == expected


def test_a_race_result_is_not_evidence_the_picked_horse_started():
    assert _absent_sigma_subject({"winner_id": "elsewhere"}, "H1", "Pick") == "SUBJECT_UNRESOLVED"
    conflicting = {"non_runners": [{"horse_id": "H2", "horse": "Pick"}]}
    assert _absent_sigma_subject(conflicting, "H1", "Pick") == "SUBJECT_UNRESOLVED"
    exact = {"non_runners": [{"horse_id": "H1", "horse": "Pick"}]}
    assert _absent_sigma_subject(exact, "H1", "Pick") == "NON_RUNNER"


def test_sigma_verify_only_does_not_open_or_write_a_run(monkeypatch, capsys):
    import sys

    from scripts.ops import run_results_sigma as sigma
    from src import preflight

    def forbidden(*args, **kwargs):
        pytest.fail("verification must not open a run or write any database row")

    monkeypatch.setattr(sys, "argv", ["sigma", "--date", "2026-12-18", "--verify-only"])
    monkeypatch.setattr(sigma, "_open_sigma_run", forbidden)
    monkeypatch.setattr(sigma, "sb_upsert", forbidden)
    monkeypatch.setattr(sigma, "_pipeline_request", forbidden)
    monkeypatch.setattr(preflight, "preflight_or_die", lambda **kwargs: None)
    monkeypatch.setattr(sigma, "load_verdicts", lambda *args, **kwargs: ([], "race_id"))
    with pytest.raises(SystemExit):
        sigma.main()
    assert "TG SUPPRESSED" in capsys.readouterr().out


def test_legacy_eligibility_and_wrongly_settled_nr_do_not_count():
    base = {"horse_id": "H1", "result_position": 1, "official_evaluation_eligible": True, "settlement_status": "SETTLED"}
    assert not governed_performance_row({**base, "truth_contract_version": "CANONICAL_TRUTH_V2"})
    current = {**base, "truth_contract_version": TRUTH_VERSION}
    assert governed_performance_row(current)
    assert not governed_performance_row({**current, "subject_is_non_runner": True})
    assert not governed_performance_row({**current, "result_position": "NR"})


def test_council_accepts_current_truth_but_still_blocks_live_retired_source():
    doc = Path(__file__).resolve().parents[1] / "docs" / "current" / "ONE_TRUTH.md"
    assert not _forbidden_term_is_live_usage(doc.read_text(encoding="utf-8").lower(), "racing api")
    assert _forbidden_term_is_live_usage("today's result source: racing api.", "racing api")


@pytest.mark.parametrize("text", [
    "Racing API fed nothing. Every pipeline row used RP HTML.",
    "Other repo holds Racing API, Supabase and trigger secrets.",
    "Six services still hold Racing API credentials (unused).",
    "Its config still pointed at the retired Racing API runner.",
])
def test_council_distinguishes_inventory_and_history_from_live_use(text):
    assert not _forbidden_term_is_live_usage(text.lower(), "racing api")
    assert _forbidden_term_is_live_usage(
        (text + " Today's result source: Racing API.").lower(), "racing api"
    )
    assert _forbidden_term_is_live_usage(
        (text + " Racing API provides today's runner results.").lower(), "racing api"
    )
