"""The narrative-disruption detector reaches Prime as a shadow signal — nothing scored moves.

NarrativeDisruptionDetector has existed since the earliest intelligence modules. Until
NARRATIVE-SHADOW-02 (2026-11-29) it only served `/api/v1/predict`. These tests pin the
shadow lane:

* it runs against the race + scored rows;
* it attaches a `narrative_disruption_shadow` dict to every scored row;
* it never modifies any scoring field;
* a failure never stops scoring;
* persistence is opt-out via env flag.
"""

from __future__ import annotations

from src.velo import narrative_disruption_shadow as nds


def _row(horse: str, **overrides) -> dict:
    row = {
        "horse": horse,
        "horse_id": f"h-{horse.lower()}",
        "velo_prime_prob": 0.2,
        "decision_tier": "Contender",
        "assigned_product": "SLE",
        "confidence_level": 0.5,
        "active_components": ["sqpe_v17", "specialist_place"],
        "captured_odds_dec": 5.0,
        "trainer": "A Trainer",
        "days_since_last_run": 20,
        "career_wins": 2,
        "career_earnings": 50000,
    }
    row.update(overrides)
    return row


def _champion_row(horse: str) -> dict:
    # Triggers _is_champion_return: 5+ wins AND 90+ days since last start.
    return _row(horse, career_wins=7, days_since_last_run=120, captured_odds_dec=3.0, career_earnings=1_500_000)


def _media_darling_row(horse: str) -> dict:
    # Triggers _find_media_darling / _is_media_darling: odds < 4 AND prize > 1,000,000.
    return _row(horse, captured_odds_dec=2.5, career_earnings=2_000_000)


def _plain_race(race_id: str = "r1") -> dict:
    return {
        "race_id": race_id,
        "date": "2026-11-29",
        "race_name": "Handicap",
        "course": "Newcastle",
        "is_group_race": False,
        "race_prize": 15000,
    }


def _group_race(race_id: str = "r2") -> dict:
    return {
        "race_id": race_id,
        "date": "2026-11-29",
        "race_name": "Gold Cup",
        "course": "Ascot",
        "is_group_race": True,
        "race_prize": 1_000_000,
    }


# ── detection ──────────────────────────────────────────────────────────────


def test_a_race_with_no_strong_narrative_returns_ok_with_no_story() -> None:
    rows = [_row("Alpha"), _row("Bravo"), _row("Charlie")]
    reading = nds.detect_for_race(_plain_race(), rows)
    assert reading["status"] == "OK"
    assert reading["story"] is None
    assert reading["disruption_risk"] == 0.0
    assert reading["narrative_runner_count"] == 0
    assert len(reading["runners"]) == 3
    assert all(r["on_narrative"] is False for r in reading["runners"])


def test_a_champion_return_in_a_group_race_is_flagged_with_disruption_risk() -> None:
    rows = [_champion_row("Hero"), _row("Beta"), _row("Gamma")]
    reading = nds.detect_for_race(_group_race(), rows)
    assert reading["status"] == "OK"
    assert reading["story"] == "champion_return"
    # base 0.8 * group-race 1.3 = 1.04, capped to 1.0
    assert reading["disruption_risk"] == 1.0
    assert reading["contrarian_opportunity"] is True
    assert reading["narrative_runner_count"] == 1
    hero = next(r for r in reading["runners"] if r["horse"] == "Hero")
    assert hero["on_narrative"] is True


def test_a_media_darling_in_a_large_prize_race_is_picked_up() -> None:
    # No champion return, so we fall through to media_darling.
    rows = [_media_darling_row("Celebrity"), _row("Also Ran")]
    reading = nds.detect_for_race(_group_race(), rows)
    assert reading["story"] == "media_darling"
    assert reading["narrative_runner_count"] == 1


# ── invariant: no scoring field is modified ────────────────────────────────


def test_attach_never_touches_any_scoring_field() -> None:
    rows = [_champion_row("Hero"), _row("Beta")]
    before = [dict(r) for r in rows]
    nds.attach_to_scorecard_rows(_group_race(), rows, persist=False)
    for b, a in zip(before, rows, strict=True):
        for key in ("velo_prime_prob", "decision_tier", "assigned_product",
                    "confidence_level", "active_components"):
            assert a[key] == b[key], f"{key} changed on {a['horse']}"


def test_every_row_gets_a_shadow_block_even_in_a_boring_race() -> None:
    rows = [_row("Alpha"), _row("Bravo")]
    nds.attach_to_scorecard_rows(_plain_race(), rows, persist=False)
    for r in rows:
        assert "narrative_disruption_shadow" in r
        block = r["narrative_disruption_shadow"]
        assert block["status"] == "OK"
        assert block["story"] is None
        assert block["on_narrative"] is False
        assert block["contrarian_opportunity"] is False


# ── env disable ────────────────────────────────────────────────────────────


def test_env_flag_disables_the_detector(monkeypatch) -> None:
    monkeypatch.setenv("VELO_NARRATIVE_SHADOW_ENABLED", "0")
    reading = nds.detect_for_race(_group_race(), [_champion_row("Hero")])
    assert reading == {"status": "DISABLED", "story": None, "runners": []}


# ── persistence ────────────────────────────────────────────────────────────


def test_persist_rows_writes_one_row_per_runner_with_shared_story() -> None:
    captured: list[list[dict]] = []

    def fake_upsert(rows: list[dict]) -> int:
        captured.append(rows)
        return len(rows)

    rows = [_champion_row("Hero"), _row("Beta"), _row("Gamma")]
    reading = nds.detect_for_race(_group_race("race-123"), rows)
    out = nds.persist_rows(_group_race("race-123"), reading, rows, upsert=fake_upsert)
    assert out["status"] == "OK"
    assert out["written"] == 3
    (payload,) = captured
    assert {r["horse"] for r in payload} == {"Hero", "Beta", "Gamma"}
    stories = {r["story"] for r in payload}
    assert stories == {"champion_return"}
    assert {r["on_narrative"] for r in payload} == {True, False}


def test_persist_rows_skips_when_lineage_missing() -> None:
    rows = [_row("Alpha")]
    out = nds.persist_rows({}, {"status": "OK", "runners": []}, rows, upsert=lambda _: 1)
    assert out == {"status": "SKIPPED_NO_LINEAGE", "written": 0}


def test_persist_rows_skips_when_reading_was_disabled() -> None:
    rows = [_row("Alpha")]
    out = nds.persist_rows(_plain_race(), {"status": "DISABLED", "runners": []}, rows, upsert=lambda _: 1)
    assert out == {"status": "SKIPPED_NO_READING", "written": 0}


def test_persist_rows_swallows_writer_failures() -> None:
    def broken_upsert(_rows: list[dict]) -> int:
        raise RuntimeError("network")

    rows = [_row("Alpha")]
    reading = nds.detect_for_race(_plain_race(), rows)
    out = nds.persist_rows(_plain_race(), reading, rows, upsert=broken_upsert)
    assert out["status"] == "WRITE_ERROR"
    assert out["written"] == 0
    assert "RuntimeError" in out["error"]


# ── fail-soft ──────────────────────────────────────────────────────────────


def test_attach_catches_any_exception_from_the_detector(monkeypatch) -> None:
    import app.intelligence.narrative_disruption as nd_mod

    class Boom:
        def __init__(self):
            self.known_narratives = []

        def detect_market_story(self, _race):
            raise RuntimeError("detector exploded")

    monkeypatch.setattr(nd_mod, "NarrativeDisruptionDetector", Boom)
    rows = [_row("Alpha"), _row("Bravo")]
    out = nds.attach_to_scorecard_rows(_plain_race(), rows, persist=False)
    assert out["status"] == "ERROR"
    for r in rows:
        assert r["narrative_disruption_shadow"]["status"] == "ERROR"
        assert r["narrative_disruption_shadow"]["story"] is None


# ── name normalisation ─────────────────────────────────────────────────────


def test_norm_name_strips_accents_brackets_and_punctuation() -> None:
    assert nds._norm_name("Côte d'Ivoire (IRE)") == "cotedivoire"
    assert nds._norm_name("  Media  Darling  ") == "mediadarling"
    assert nds._norm_name(None) == ""
