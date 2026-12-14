"""Offline shadow ablation from frozen runner packets plus verified RP results.

Reads an operator-prepared JSONL export; never writes model artifacts, scores,
verdicts or learning events. See docs/engineering/FACTUAL_FAMILY_CHALLENGER.md.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from src.velo.formfav_feature_contract import scan_banned_fields

HISTORY = ("days_since_last_run", "runs_90d", "win_rate", "place_rate", "average_position")
CONNECTIONS = ("current_jockey_pair_win_rate", "current_trainer_win_rate")
COURSE = ("course_win_rate", "course_place_rate", "distance_win_rate", "going_win_rate")
FAMILIES = ("horse_history", "jockey_trainer", "course", "pace", "spotlight")
MIN_TRAIN_RACES = 500
MIN_HOLDOUT_RACES = 50


def number(value):
    try:
        out = float(value)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        raise ValueError("timestamp must carry its offset")
    return dt


def extract(row):
    day = date.fromisoformat(row["race_date"])
    if (
        row.get("paper_sim_only") is not True
        or row.get("production_influence") is not False
        or row.get("provider_predictions_consumed") is not False
        or row.get("eligible_for_future_fit") is not True
        or timestamp(row["created_at"]) >= timestamp(row["off_time_utc"])
        or timestamp(row["off_time_utc"]).date() != day  # conservative for this GB/IE cohort
    ):
        raise ValueError("unproven pre-off shadow packet")
    families = row["feature_families"]
    raw = families.get("formfav_raw_facts") or {}
    pace = families.get("formfav_pace_context") or {}
    if scan_banned_fields({k: v for k, v in families.items() if k.startswith("formfav_")}):
        raise ValueError("provider prediction or forbidden output")
    prior = raw.get("recentStarts")
    if prior is not None and not isinstance(prior, list):
        raise ValueError("invalid recent-start history")
    positions = []
    for start in prior or []:
        if date.fromisoformat(start["date"]) >= day:
            raise ValueError("non-prior start")
        position = number(start.get("finish_position"))
        if position is not None and position >= 1:
            positions.append(position)
    h = families.get("canonical_history") or {}
    speed = pace.get("speedMap") or {}
    spotlight = (families.get("rp_spotlight_facts") or {}).get("family_counts") or {}
    # Total literal Spotlight facts, not model predictions or raw text.
    fact_counts = [v for v in map(number, spotlight.values()) if v is not None and v >= 0]
    return {
        "horse_history": [
            *(number(h.get(k)) for k in HISTORY),
            len(prior) if prior is not None else None,
            sum(positions) / len(positions) if positions else None,
        ],
        "jockey_trainer": [number(h.get(k)) for k in CONNECTIONS],
        "course": [number(h.get(k)) for k in COURSE],
        "pace": [number(speed.get("earlySpeedIndex")), number(speed.get("settlingPosition"))],
        "spotlight": [sum(fact_counts) if fact_counts else None],
    }


def complete_races(rows):
    by_race = defaultdict(list)
    rejected = Counter()
    for row in rows:
        key = (row.get("race_date"), row.get("race_id"))
        if not all(key):
            rejected["missing_race_identity"] += 1
            continue
        by_race[key].append(row)
    races = []
    for (day, _), group in sorted(by_race.items()):
        try:
            ids = [r["horse_id"] for r in group]
            if (
                len(group) < 2
                or any(not h for h in ids)
                or len(set(ids)) != len(ids)
                or any(r["expected_runners"] != len(group) for r in group)
                or len({timestamp(r["off_time_utc"]) for r in group}) != 1
            ):
                raise ValueError("incomplete or duplicated field")
            if any(
                r.get("result_source") != "racing_post_verified"
                or r.get("settled_starter") is not True
                or type(r.get("won")) is not bool
                for r in group
            ):
                raise ValueError("unverified or nonstarter result")
            labels = [int(r["won"]) for r in group]
            if sum(labels) != 1:
                raise ValueError("race lacks one unique winner")
            primes = [number(r["feature_families"]["prime_baseline_snapshot"]["velo_prime_prob"]) for r in group]
            if any(p is None or not 0 < p <= 1 for p in primes):
                raise ValueError("invalid frozen Prime baseline")
            races.append((day, primes, [extract(r) for r in group], labels))
        except (TypeError, ValueError, KeyError, AttributeError):
            # Report fixed categories only; untrusted export values are not logged.
            rejected["invalid_or_incomplete_race"] += 1
    return races, dict(rejected)


def vector(prime, families, enabled):
    features = [math.log(prime)]
    for family in enabled:
        for value in families[family]:
            features.extend((0.0 if value is None else value, float(value is None)))
    return features


def has_family_evidence(features, family):
    values = features[family]
    if family == "horse_history":
        # Existing canonical history alone is not evidence for the new FormFav
        # recent-start inputs. Require a non-empty provider history here.
        return bool(values[-2])
    return any(value is not None for value in values)


def evaluate(rows, *, train_through, holdout_from):
    if date.fromisoformat(train_through) >= date.fromisoformat(holdout_from):
        raise ValueError("training must end before holdout begins")
    races, rejected = complete_races(rows)
    train = [r for r in races if r[0] <= train_through]
    holdout = [r for r in races if r[0] >= holdout_from]
    race_coverage = {
        split: {
            family: sum(any(has_family_evidence(f, family) for f in fs) for _, _, fs, _ in cohort)
            for family in FAMILIES
        }
        for split, cohort in (("train", train), ("holdout", holdout))
    }
    result = {
        "state": "INSUFFICIENT_SETTLED_EVIDENCE",
        "production_influence": False,
        "train_races": len(train),
        "holdout_races": len(holdout),
        "rejected": rejected,
        "train_through": train_through,
        "holdout_from": holdout_from,
        "race_coverage": race_coverage,
        "coverage": {
            split: {
                family: sum(any(v is not None for v in f[family]) for _, _, fs, _ in cohort for f in fs)
                for family in FAMILIES
            }
            for split, cohort in (("train", train), ("holdout", holdout))
        },
    }
    if len(train) < MIN_TRAIN_RACES or len(holdout) < MIN_HOLDOUT_RACES:
        return result

    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    metrics, skipped = {}, {}
    variants = {
        "frozen_prime": None,
        "refitted_prime_only": (),
        **{f"add_{family}": (family,) for family in FAMILIES},
        "add_all": FAMILIES,
    }
    for name, enabled in variants.items():
        missing = [
            family
            for family in enabled or ()
            if race_coverage["train"][family] < MIN_TRAIN_RACES or race_coverage["holdout"][family] < MIN_HOLDOUT_RACES
        ]
        if missing:
            skipped[name] = missing
            continue
        model = None
        if enabled is not None:
            model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500))
            model.fit(
                [vector(p, f, enabled) for _, ps, fs, _ in train for p, f in zip(ps, fs, strict=True)],
                [label for _, _, _, labels in train for label in labels],
            )
        losses, briers, wins = [], [], []
        for _, ps, fs, labels in holdout:
            scores = (
                ps
                if model is None
                else model.predict_proba([vector(p, f, enabled) for p, f in zip(ps, fs, strict=True)])[:, 1]
            )
            prob = [max(float(v), 1e-12) for v in scores]
            prob = [v / sum(prob) for v in prob]
            winner = labels.index(1)
            losses.append(-math.log(prob[winner]))
            briers.append(sum((p - y) ** 2 for p, y in zip(prob, labels, strict=True)))
            wins.append(prob[winner] == max(prob) and prob.count(prob[winner]) == 1)
        metrics[name] = {
            "race_log_loss": sum(losses) / len(holdout),
            "race_brier": sum(briers) / len(holdout),
            "unique_top1_wins": sum(wins),
        }
    return {**result, "state": "OFFLINE_SHADOW_EVALUATED", "matched_holdout": metrics, "skipped_variants": skipped}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--train-through", required=True)
    parser.add_argument("--holdout-from", required=True)
    args = parser.parse_args()
    with args.export.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    print(json.dumps(evaluate(rows, train_through=args.train_through, holdout_from=args.holdout_from), indent=2))


if __name__ == "__main__":
    main()
