from pathlib import Path

import pandas as pd

from scripts.ops.stages import stage_prime_scoring_loop as stage


def test_nds_engine_is_wired_and_returns_runner_results():
    runners = pd.DataFrame([
        {"horse": "Example One", "sp_decimal": 3.0, "date": "2026-12-14"},
        {"horse": "Example Two", "sp_decimal": 6.0, "date": "2026-12-14"},
    ])
    results = stage._NDS().analyze_race(runners, pd.DataFrame())
    assert {row.horse_name for row in results} == {"Example One", "Example Two"}
    # The current invocation has no historical or odds-movement evidence
    # and defaults overround to 1.0 (below the NDS threshold).
    assert all(row.nds_score == 0 for row in results)


def test_nds_is_observable_and_unwired_chains_are_explicit():
    source = Path(stage.__file__).read_text(encoding="utf-8")
    assert 'log.warning("[NDS] wire-in skipped: %s", _nds_err)' in source
    assert 'history=absent market_overround=default odds_history=absent' in source
    assert "_run_chains(" not in source
    for field in ("chain_pace_shape", "chain_narrative", "chain_market_status"):
        assert f'_p["{field}"] = "unavailable"' in source
