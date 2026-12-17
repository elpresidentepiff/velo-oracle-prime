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
