from copy import deepcopy

from scripts.research import evaluate_factual_family_challenger as challenger


def _race(day):
    return [
        {
            "race_id": day,
            "race_date": day,
            "horse_id": str(i),
            "created_at": f"{day}T07:00:00+00:00",
            "off_time_utc": f"{day}T12:00:00+00:00",
            "expected_runners": 2,
            "result_source": "racing_post_verified",
            "settled_starter": True,
            "won": i == 1,
            "paper_sim_only": True,
            "production_influence": False,
            "provider_predictions_consumed": False,
            "eligible_for_future_fit": True,
            "feature_families": {
                "prime_baseline_snapshot": {"velo_prime_prob": 0.6 if i == 1 else 0.4},
                "formfav_raw_facts": {"recentStarts": [{"date": "2026-11-01", "finish_position": i}]},
                "canonical_history": {"current_trainer_win_rate": 0.25, "course_win_rate": 0.2},
            },
        }
        for i in (1, 2)
    ]


def test_no_fit_on_one_meeting():
    report = challenger.evaluate(_race("2026-12-14"), train_through="2026-12-13", holdout_from="2026-12-14")
    assert report["holdout_races"] == 1
    assert report["coverage"]["holdout"]["horse_history"] == 2
    assert report["coverage"]["holdout"]["spotlight"] == 0
    assert report["state"] == "INSUFFICIENT_SETTLED_EVIDENCE"


def test_rejects_leakage_and_incomplete_fields():
    good = _race("2026-12-14")
    for bad_key, bad_value in (
        ("created_at", "2026-12-14T12:00:00+00:00"),
        ("settled_starter", False),
        ("horse_id", "2"),
    ):
        rows = deepcopy(good)
        rows[0][bad_key] = bad_value
        assert not challenger.complete_races(rows)[0]
    rows = deepcopy(good)
    rows[0]["feature_families"]["formfav_raw_facts"]["winProbability"] = 0.9
    assert not challenger.complete_races(rows)[0]
    rows = deepcopy(good)
    rows[0]["feature_families"]["formfav_raw_facts"]["recentStarts"][0]["date"] = "2026-12-14"
    assert not challenger.complete_races(rows)[0]
    assert not challenger.complete_races(good[:1])[0]


def test_each_family_is_evaluated_on_same_frozen_holdout(monkeypatch):
    monkeypatch.setattr(challenger, "MIN_TRAIN_RACES", 2)
    monkeypatch.setattr(challenger, "MIN_HOLDOUT_RACES", 1)
    rows = _race("2026-12-11") + _race("2026-12-12") + _race("2026-12-14")
    report = challenger.evaluate(rows, train_through="2026-12-12", holdout_from="2026-12-14")
    assert report["state"] == "OFFLINE_SHADOW_EVALUATED"
    assert report["train_races"] == 2 and report["holdout_races"] == 1
    assert set(report["matched_holdout"]) == {
        "frozen_prime",
        "refitted_prime_only",
        "add_horse_history",
        "add_jockey_trainer",
        "add_course",
    }
    assert report["skipped_variants"]["add_all"] == ["pace", "spotlight"]
    assert report["matched_holdout"]["frozen_prime"]["unique_top1_wins"] == 1
