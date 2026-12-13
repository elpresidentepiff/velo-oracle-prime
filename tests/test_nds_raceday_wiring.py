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
    assert all(0 <= row.nds_score <= 1 for row in results)


def test_nds_and_chains_failures_are_not_silent():
    source = Path(stage.__file__).read_text(encoding="utf-8")
    assert 'log.warning("[NDS] wire-in skipped: %s", _nds_err)' in source
    assert 'log.warning("[CHAINS] wire-in skipped: %s", _chain_err)' in source
    assert '_p.setdefault("chain_pace_shape", "unavailable")' in source
