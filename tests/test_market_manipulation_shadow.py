"""The market-manipulation detector reaches Prime as a shadow signal — nothing scored moves.

The MarketManipulationDetector has existed since the earliest intelligence modules. Until
2026-11-29 it only served `/api/v1/predict`. These tests pin the shadow lane:

* it runs against pre-off `formfav_market_snapshots`;
* it attaches a `market_manipulation_shadow` dict to every scored row;
* it never modifies any scoring field;
* a failure never stops scoring;
* nothing after the off is ever read.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.velo import market_manipulation_shadow as mms

OFF = datetime(2026, 11, 29, 14, 30, tzinfo=UTC)
RACE = {
    "race_id": "999100",
    "date": "2026-11-29",
    "country": "gb",
    "meeting_slug": "newcastle_aw",
    "race_number": 4,
    "off_time_utc": OFF.isoformat(),
}


def _snap(minutes_before: float, price: float | None, horse: str) -> dict:
    return {
        "captured_at": (OFF - timedelta(minutes=minutes_before)).isoformat(),
        "horse_name": horse,
        "best_win": price,
    }


def _rows(*names: str) -> list[dict]:
    return [{"horse": name, "horse_id": f"h-{i}", "velo_prime_prob": 0.2} for i, name in enumerate(names, start=1)]


# ── identity ─────────────────────────────────────────────────────────────────


def test_provider_race_key_uses_an_explicit_key_when_present() -> None:
    assert (
        mms._resolve_provider_race_key({"provider_race_key": "formfav:gb:2026-11-29:ascot:r1"})
        == "formfav:gb:2026-11-29:ascot:r1"
    )


def test_provider_race_key_is_built_from_country_date_slug_and_race_number() -> None:
    key = mms._resolve_provider_race_key(RACE)
    assert key == "formfav:gb:2026-11-29:newcastle_aw:r4"


def test_an_incomplete_race_has_no_key_and_detection_short_circuits() -> None:
    assert mms._resolve_provider_race_key({"date": "2026-11-29", "country": "gb"}) is None
    out = mms.detect_for_race({"date": "2026-11-29"}, _rows("Alpha"), fetch=lambda path: [])
    assert out == {"status": "NO_PROVIDER_KEY", "runners": []}


# ── pre-off discipline ───────────────────────────────────────────────────────


def test_snapshots_at_or_after_the_off_are_never_used() -> None:
    history = [
        _snap(120, 5.0, "Alpha"),
        _snap(60, 4.5, "Alpha"),
        _snap(5, 4.0, "Alpha"),
        _snap(0, 3.0, "Alpha"),
        _snap(-5, 2.5, "Alpha"),
    ]
    captured = {"calls": 0}

    def fake_fetch(path: str) -> list[dict]:
        captured["calls"] += 1
        return history

    rows = _rows("Alpha")
    reading = mms.detect_for_race(RACE, rows, fetch=fake_fetch)
    assert reading["status"] == "OK"
    # Only the three pre-off prices feed the runner history.
    assert reading["runners"][0]["snapshot_count"] == 3


def test_a_lookback_horizon_drops_very_old_prices() -> None:
    history = [_snap(240, 10.0, "Alpha"), *[_snap(mins, 10 - mins / 60, "Alpha") for mins in (170, 60, 30, 5)]]
    reading = mms.detect_for_race(RACE, _rows("Alpha"), fetch=lambda p: history)
    # 240 minutes out is beyond the 180-minute default lookback.
    assert reading["runners"][0]["snapshot_count"] == 4


# ── detector output surfaces on each row ─────────────────────────────────────


def test_every_row_gets_a_shadow_block_even_with_no_snapshots() -> None:
    rows = _rows("Alpha", "Bravo")
    reading = mms.attach_to_scorecard_rows(RACE, rows, fetch=lambda p: [], persist=False)
    assert reading["status"] == "NO_SNAPSHOTS"
    for row in rows:
        assert row["market_manipulation_shadow"]["status"] == "NO_SNAPSHOTS"
        assert row["market_manipulation_shadow"]["flag"] is False
        assert row["market_manipulation_shadow"]["confidence"] == 0.0


def test_a_late_plunge_is_flagged_and_lands_on_that_row_only() -> None:
    history = [
        # Alpha: 10.0 -> 3.5 inside the last 10 minutes = 65% drop => confidence >= 0.65.
        _snap(60, 10.0, "Alpha"),
        _snap(30, 10.0, "Alpha"),
        _snap(8, 5.5, "Alpha"),
        _snap(3, 3.5, "Alpha"),
        # Bravo: flat.
        _snap(60, 4.0, "Bravo"),
        _snap(30, 4.0, "Bravo"),
        _snap(8, 4.0, "Bravo"),
        _snap(3, 4.0, "Bravo"),
    ]
    rows = _rows("Alpha", "Bravo")
    mms.attach_to_scorecard_rows(RACE, rows, fetch=lambda p: history, persist=False)
    alpha = rows[0]["market_manipulation_shadow"]
    bravo = rows[1]["market_manipulation_shadow"]
    assert alpha["flag"] is True
    assert alpha["pattern"] == "late_plunge"
    assert alpha["confidence"] > 0.65
    assert bravo["flag"] is False
    assert bravo["pattern"] is None


# ── no scoring field is touched ──────────────────────────────────────────────


SCORING_FIELDS = (
    "velo_prime_prob",
    "sqpe_v17_prob",
    "decision_tier",
    "assigned_product",
    "confidence_level",
    "active_components",
    "excluded_from_ensemble",
    "ensemble_version",
    "rank",
    "sp_dec",
    "is_fav",
)


def test_shadow_run_leaves_every_scoring_field_untouched() -> None:
    history = [_snap(60, 8.0, "Alpha"), _snap(30, 8.0, "Alpha"), _snap(3, 5.5, "Alpha")]
    rows = [
        {
            "horse": "Alpha",
            "horse_id": "h-1",
            "velo_prime_prob": 0.2345,
            "sqpe_v17_prob": 0.19,
            "decision_tier": "A",
            "assigned_product": "WIN_ONLY",
            "confidence_level": "HIGH",
            "active_components": ["sqpe", "intent"],
            "excluded_from_ensemble": False,
            "ensemble_version": "v1",
            "rank": 1,
            "sp_dec": 5.5,
            "is_fav": 0.0,
        }
    ]
    snapshot = {k: rows[0][k] for k in SCORING_FIELDS}
    mms.attach_to_scorecard_rows(RACE, rows, fetch=lambda p: history, persist=False)
    for key in SCORING_FIELDS:
        assert rows[0][key] == snapshot[key], key


def test_env_switch_can_disable_the_shadow_lane(monkeypatch) -> None:
    monkeypatch.setenv("VELO_MANIPULATION_SHADOW_ENABLED", "0")
    out = mms.detect_for_race(RACE, _rows("Alpha"), fetch=lambda p: [])
    assert out == {"status": "DISABLED", "runners": []}


# ── fail-soft ────────────────────────────────────────────────────────────────


def test_a_broken_fetch_never_stops_scoring_and_rows_still_get_a_block() -> None:
    def boom(path: str) -> list[dict]:
        raise RuntimeError("Supabase went away")

    rows = _rows("Alpha", "Bravo")
    reading = mms.attach_to_scorecard_rows(RACE, rows, fetch=boom, persist=False)
    assert reading["status"] == "ERROR" and "Supabase went away" in reading["error"]
    for row in rows:
        assert row["market_manipulation_shadow"]["status"] == "ERROR"


# ── persistence contract ─────────────────────────────────────────────────────


def test_persist_writes_one_row_per_runner_with_race_lineage() -> None:
    history = [
        _snap(60, 10.0, "Alpha"),
        _snap(30, 10.0, "Alpha"),
        _snap(3, 3.5, "Alpha"),
        _snap(60, 4.0, "Bravo"),
        _snap(30, 4.0, "Bravo"),
        _snap(3, 4.0, "Bravo"),
    ]
    rows = _rows("Alpha", "Bravo")
    captured: list[list[dict]] = []
    mms.attach_to_scorecard_rows(
        RACE,
        rows,
        fetch=lambda p: history,
        persist=False,  # default path tested below
    )
    # Now call persist directly with an injected writer.
    reading = mms.detect_for_race(RACE, rows, fetch=lambda p: history)
    for row in rows:
        row["market_manipulation_shadow"] = next(r for r in reading["runners"] if r["horse"] == row["horse"])
    out = mms.persist_rows(RACE, reading, rows, upsert=lambda payload: captured.append(payload) or len(payload))

    assert out == {"status": "OK", "written": 2}
    written = captured[0]
    assert {r["horse"] for r in written} == {"Alpha", "Bravo"}
    row = next(r for r in written if r["horse"] == "Alpha")
    assert row["run_date"] == "2026-11-29"
    assert row["race_id"] == "999100"
    assert row["horse_id"] == "h-1"
    assert row["provider_race_key"] == "formfav:gb:2026-11-29:newcastle_aw:r4"
    assert row["flag"] is True
    assert row["pattern"] == "late_plunge"
    assert 0.0 <= row["confidence"] <= 1.0
    # Hard Law 3: no scoring field gets smuggled into the shadow row.
    forbidden = {"velo_prime_prob", "decision_tier", "assigned_product"}
    assert forbidden.isdisjoint(row.keys())


def test_persist_is_skipped_without_run_date_or_race_id() -> None:
    out = mms.persist_rows(
        {"race_id": "x"}, {"runners": []}, [], upsert=lambda p: (_ for _ in ()).throw(AssertionError("must not write"))
    )
    assert out == {"status": "SKIPPED_NO_LINEAGE", "written": 0}


def test_persist_swallows_writer_errors() -> None:
    def boom(_payload: list[dict]) -> int:
        raise RuntimeError("REST 500")

    out = mms.persist_rows(RACE, {"runners": [], "provider_race_key": "pk"}, _rows("Alpha"), upsert=boom)
    assert out["status"] == "WRITE_ERROR" and out["written"] == 0


# ── the scoring function is wired to this module ─────────────────────────────


def test_scoring_function_calls_the_shadow_attach() -> None:
    """The shadow block must sit inside score_race_velo_prime, just before the final return."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "app/services/velo_prime_service.py"
    body = src.read_text(encoding="utf-8")
    start = body.index("def score_race_velo_prime(")
    # score_race_velo_prime is the only top-level function after this point until the module ends.
    function_body = body[start:]
    assert "from src.velo.market_manipulation_shadow import attach_to_scorecard_rows" in function_body
    assert "attach_to_scorecard_rows(race, results)" in function_body
    assert "market_manipulation_shadow" in function_body
    # The attach call must precede verdict_explanation / return.
    attach_at = function_body.index("attach_to_scorecard_rows(race, results)")
    return_at = function_body.index("\n    return results", attach_at)
    assert attach_at < return_at
