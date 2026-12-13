"""
retrain_sqpe_clean.py — SQPE v18 clean retrain

Trains two artifacts:
  sqpe_v18_clean        — 15 features, no SP group, no RPR/TS, no doctrine
  sqpe_v18_sp_challenger — 20 features, adds SP group as a named shadow challenger

Design decisions:
- Hard date split: train <= 2023-12-31, holdout >= 2024-01-01
  Preprocessing (median imputer) is fitted on train period ONLY.
- SP features excluded from clean model: train uses settled SP, scorer uses
  pre-off best_odds_decimal. Known mismatch; excluded until Phase 2 backfill.
- RPR/TS excluded: same-race contamination confirmed in v17 (rpr_vs_field = 0.40 importance).
- Doctrine scores excluded: all zero at score time (Racing API dead), training had
  populated values — distribution mismatch proven.
- Never tune hyperparameters against the holdout set.

Usage:
  PYTHONPATH=. venv/bin/python scripts/ops/retrain_sqpe_clean.py
  PYTHONPATH=. venv/bin/python scripts/ops/retrain_sqpe_clean.py --dry-run
  PYTHONPATH=. venv/bin/python scripts/ops/retrain_sqpe_clean.py --skip-challenger
"""

import argparse
import hashlib
import json
import os
import pickle
import sys
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import log_loss, roc_auc_score

# ─── Feature contracts ──────────────────────────────────────────────────────

# 15-feature clean set: no SP, no RPR/TS, no doctrine, train/serve parity confirmed
CLEAN_FEATURES = [
    # race-context (5)
    "dist_f", "going_code", "is_aw", "field_size", "wgt_lbs",
    # runner (6)
    "class_num", "age_num", "or_num", "or_vs_field", "draw_num", "draw_pct",
    # form — temporally guarded with date < race_date in parquet (confirmed)
    "runs_since_win", "runs_since_place",
    "curr_or_minus_last_win_or", "curr_or_minus_best_or",
]

# 5 SP-derived features excluded from Phase 1 clean model.
# Trained on settled SP; scored with pre-off best_odds_decimal. Known mismatch.
SP_FEATURES = ["sp_dec", "log_sp", "implied_prob", "sp_rank", "is_fav"]

# 20-feature challenger: clean 15 + SP group
CHALLENGER_FEATURES = CLEAN_FEATURES + SP_FEATURES

# Phase 2 (ABANDONED): included odds_contraction_score + odds_resilience_score
# which are Racing API features — populated in training parquet but zero at serve time.
# AUC=0.7979 vs sp_challenger 0.7981: no lift, and the evaluation is compromised.
# DO NOT WIRE Phase2 to shadow scoring.

# Phase 2b: SP challenger + 5 recoverable doctrine features ONLY.
# All 5 are computed live in v17_feature_extractor.py from horse run history.
# No Racing API dependency. Train/serve parity confirmed.
PHASE2B_DOCTRINE_FEATURES = [
    "distance_fit_score",   # wins+places at ±20% distance — v17_extractor:239
    "going_fit_score",      # wins+places on same going bucket — v17_extractor:237
    "jockey_switch_intent", # 1.0 if jockey changed from last run — v17_extractor:254
    "trainer_timing_score", # trainer recent win rate — v17_extractor:250
    "mark_compression_score",  # (best_or - curr_or) / best_or — v17_extractor:217
]
PHASE2B_FEATURES = CHALLENGER_FEATURES + PHASE2B_DOCTRINE_FEATURES

# fillna rules — applied to both models
FILLNA: dict = {
    "dist_f":                   None,   # median — computed from train below
    "class_num":                0.0,
    "or_num":                   0.0,
    "or_vs_field":              0.0,
    "draw_num":                 0.0,
    "draw_pct":                 0.0,
    "runs_since_win":           None,   # field_size — per-row rule, applied below
    "runs_since_place":         None,   # field_size
    "curr_or_minus_last_win_or": 0.0,
    "curr_or_minus_best_or":    0.0,
    # SP group (challenger only)
    "sp_dec":                   10.0,
    "log_sp":                   None,   # derived from sp_dec after fill
    "implied_prob":             None,   # derived from sp_dec after fill
    "sp_rank":                  None,   # rank within race — median fill from train
    "is_fav":                   0.0,
    # Phase 2b doctrine — fillna 0 (absent = no prior history at this trip/going)
    # All 5 are live-computable from horse_runs; Racing API features excluded.
    "distance_fit_score":       0.0,
    "going_fit_score":          0.0,
    "jockey_switch_intent":     0.0,
    "trainer_timing_score":     0.0,
    "mark_compression_score":   0.0,
}

PARQUET_PATH = "data/raceform_v17_features.parquet"
TRAIN_CUTOFF = "2023-12-31"
HOLDOUT_START = "2024-01-01"

GBM_PARAMS = dict(
    n_estimators=300,
    learning_rate=0.05,
    max_depth=5,
    min_samples_leaf=50,
    subsample=0.8,
    max_features="sqrt",
    random_state=42,
)


# ─── Helpers ────────────────────────────────────────────────────────────────

def contract_hash(features: list[str]) -> str:
    return hashlib.sha256("|".join(sorted(features)).encode()).hexdigest()[:12]


def apply_fillna(df: pd.DataFrame, features: list[str], dist_f_median: float,
                 sp_rank_median: float) -> pd.DataFrame:
    df = df.copy()
    if "dist_f" in features:
        df["dist_f"] = df["dist_f"].fillna(dist_f_median)
    for col in ["runs_since_win", "runs_since_place"]:
        if col in features:
            df[col] = df[col].fillna(df["field_size"])
    for col, val in FILLNA.items():
        if col in features and val is not None:
            df[col] = df[col].fillna(val)
    # SP-derived columns that depend on sp_dec fill
    if "sp_dec" in features:
        df["log_sp"] = np.log(df["sp_dec"].clip(1.01, 200))
        df["implied_prob"] = 1.0 / df["sp_dec"].clip(1.01, 200)
    if "sp_rank" in features:
        df["sp_rank"] = df["sp_rank"].fillna(sp_rank_median)
    return df


def top1_accuracy(df: pd.DataFrame, prob_col: str) -> float:
    """Fraction of races where the highest-probability horse won."""
    race_groups = df.groupby("race_id")
    correct = 0
    total = 0
    for _, grp in race_groups:
        if grp["target"].sum() == 0:
            continue
        predicted_winner_idx = grp[prob_col].idxmax()
        correct += int(grp.loc[predicted_winner_idx, "target"] == 1)
        total += 1
    return correct / total if total > 0 else float("nan")


def eval_report(df: pd.DataFrame, prob_col: str, label: str) -> dict:
    auc = roc_auc_score(df["target"], df[prob_col])
    ll = log_loss(df["target"], df[prob_col])
    t1 = top1_accuracy(df, prob_col)
    # OR-naive baseline: pick lowest or_num (best-handicapped) per race
    if "or_num" in df.columns:
        df = df.copy()
        df["_or_rank"] = df.groupby("race_id")["or_num"].rank(method="min", ascending=False)
        t1_or = top1_accuracy(df.assign(**{prob_col: -df["_or_rank"]}), prob_col)
    else:
        t1_or = float("nan")

    rows_per_surface = {}
    t1_per_surface = {}
    for surface, grp in df.groupby("is_aw"):
        name = "AW" if surface else "Turf"
        rows_per_surface[name] = len(grp)
        t1_per_surface[name] = top1_accuracy(grp, prob_col)

    sp_bands = {}
    if "sp_dec" in df.columns:
        bands = [(1.0, 2.5, "1.0-2.5"), (2.5, 5.0, "2.5-5.0"),
                 (5.0, 10.0, "5.0-10.0"), (10.0, 999, "10.0+")]
        for lo, hi, name in bands:
            grp = df[(df["sp_dec"] >= lo) & (df["sp_dec"] < hi)]
            if len(grp) > 100:
                sp_bands[name] = {
                    "n": len(grp),
                    "top1": round(top1_accuracy(grp, prob_col), 4),
                }

    print(f"\n── {label} ──")
    print(f"  AUC:          {auc:.4f}")
    print(f"  LogLoss:      {ll:.4f}")
    print(f"  Top-1 acc:    {t1:.4f}  (OR-naive: {t1_or:.4f})")
    for surf, t in t1_per_surface.items():
        print(f"  Top-1 {surf:4s}:  {t:.4f}  (n={rows_per_surface[surf]:,})")
    for band, s in sp_bands.items():
        print(f"  SP {band}:  top1={s['top1']:.4f}  (n={s['n']:,})")

    return {
        "auc": round(auc, 4),
        "log_loss": round(ll, 4),
        "top1_accuracy": round(t1, 4),
        "top1_or_naive": round(t1_or, 4),
        "top1_by_surface": {k: round(v, 4) for k, v in t1_per_surface.items()},
        "sp_band_top1": sp_bands,
    }


def save_model(model, features: list[str], metrics: dict, name: str,
               train_rows: int, holdout_rows: int, holdout_races: int,
               holdout_win_rate: float, dry_run: bool) -> None:
    out_dir = f"models/{name}"
    if dry_run:
        print(f"  [dry-run] would write to {out_dir}/")
        return
    os.makedirs(out_dir, exist_ok=True)
    pkl_path = f"{out_dir}/{name}.pkl"
    with open(pkl_path, "wb") as f:
        pickle.dump(model, f)
    meta = {
        "version": name,
        "model_type": "GradientBoostingClassifier + IsotonicCalibration",
        "feature_contract": features,
        "feature_contract_hash": contract_hash(features),
        "n_features": len(features),
        "gbm_params": GBM_PARAMS,
        "train_cutoff": TRAIN_CUTOFF,
        "holdout_start": HOLDOUT_START,
        "train_rows": train_rows,
        "holdout_rows": holdout_rows,
        "holdout_races": holdout_races,
        "holdout_win_rate": round(holdout_win_rate, 4),
        "trained_at": datetime.utcnow().isoformat(),
        "source": PARQUET_PATH,
        **metrics,
    }
    with open(f"{out_dir}/metadata.json", "w") as f:
        json.dump(meta, f, indent=2)
    print(f"  Saved → {out_dir}/")


# ─── Main ───────────────────────────────────────────────────────────────────

def main(dry_run: bool = False, skip_challenger: bool = False) -> None:
    print(f"Loading {PARQUET_PATH} ...")
    needed_cols = list(set(
        PHASE2B_FEATURES + ["target", "race_id", "horse", "date", "is_aw", "field_size"]
    ))
    df = pd.read_parquet(PARQUET_PATH, columns=needed_cols)
    print(f"  {len(df):,} rows loaded")

    df["date_parsed"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date_parsed", "target"])

    train_mask = df["date_parsed"] <= pd.Timestamp(TRAIN_CUTOFF)
    hold_mask  = df["date_parsed"] >= pd.Timestamp(HOLDOUT_START)
    train_df = df[train_mask].copy()
    hold_df  = df[hold_mask].copy()

    print(f"  Train: {len(train_df):,} rows  ({train_df['date_parsed'].min().date()} "
          f"to {train_df['date_parsed'].max().date()})")
    print(f"  Holdout: {len(hold_df):,} rows  ({hold_df['date_parsed'].min().date()} "
          f"to {hold_df['date_parsed'].max().date()})")

    # Compute fillna stats from train only
    dist_f_median = float(train_df["dist_f"].median())
    sp_rank_median = float(train_df["sp_rank"].median()) if "sp_rank" in train_df.columns else 5.0
    print(f"  dist_f median (train): {dist_f_median:.2f}")

    # ── Clean model (15 features) ──────────────────────────────────────────
    print("\nPreparing clean 15-feature set ...")
    tr_clean = apply_fillna(train_df, CLEAN_FEATURES, dist_f_median, sp_rank_median)
    ho_clean = apply_fillna(hold_df,  CLEAN_FEATURES, dist_f_median, sp_rank_median)

    X_tr = tr_clean[CLEAN_FEATURES].values
    y_tr = tr_clean["target"].values
    X_ho = ho_clean[CLEAN_FEATURES].values
    y_ho = ho_clean["target"].values

    print(f"  Train win rate: {y_tr.mean():.4f}")
    print(f"  Holdout win rate: {y_ho.mean():.4f}")

    if not dry_run:
        print("\nFitting sqpe_v18_clean (n_estimators=300) ...")
        clean_model = CalibratedClassifierCV(
            GradientBoostingClassifier(**GBM_PARAMS),
            cv=3, method="isotonic",
        )
        clean_model.fit(X_tr, y_tr)
        ho_clean["_prob"] = clean_model.predict_proba(X_ho)[:, 1]
    else:
        print("\n[dry-run] Skipping model fit for sqpe_v18_clean")
        ho_clean["_prob"] = 0.1

    metrics_clean = eval_report(ho_clean, "_prob", "sqpe_v18_clean holdout")
    save_model(
        clean_model if not dry_run else None,
        CLEAN_FEATURES, metrics_clean, "sqpe_v18_clean",
        len(tr_clean), len(ho_clean),
        ho_clean["race_id"].nunique(), float(y_ho.mean()),
        dry_run,
    )

    if skip_challenger:
        print("\nSkipping SP challenger and Phase 2 candidate (--skip-challenger).")
        return

    # ── SP challenger (20 features) ────────────────────────────────────────
    print("\nPreparing SP challenger 20-feature set ...")
    tr_chall = apply_fillna(train_df, CHALLENGER_FEATURES, dist_f_median, sp_rank_median)
    ho_chall = apply_fillna(hold_df,  CHALLENGER_FEATURES, dist_f_median, sp_rank_median)

    X_tr_c = tr_chall[CHALLENGER_FEATURES].values
    X_ho_c = ho_chall[CHALLENGER_FEATURES].values

    if not dry_run:
        print("\nFitting sqpe_v18_sp_challenger (n_estimators=300) ...")
        chall_model = CalibratedClassifierCV(
            GradientBoostingClassifier(**GBM_PARAMS),
            cv=3, method="isotonic",
        )
        chall_model.fit(X_tr_c, y_tr)
        ho_chall["_prob"] = chall_model.predict_proba(X_ho_c)[:, 1]
    else:
        print("\n[dry-run] Skipping model fit for sqpe_v18_sp_challenger")
        ho_chall["_prob"] = 0.1

    metrics_chall = eval_report(ho_chall, "_prob", "sqpe_v18_sp_challenger holdout")
    save_model(
        chall_model if not dry_run else None,
        CHALLENGER_FEATURES, metrics_chall, "sqpe_v18_sp_challenger",
        len(tr_chall), len(ho_chall),
        ho_chall["race_id"].nunique(), float(y_ho.mean()),
        dry_run,
    )

    # ── Phase 2b candidate (25 features) — SP + 5 recoverable doctrine ────
    # Phase 2 (27f) is ABANDONED: included odds_contraction/resilience which are
    # Racing API-dead. This is the clean doctrine evaluation with train/serve parity.
    print("\nPreparing Phase 2b candidate 25-feature set ...")
    tr_p2b = apply_fillna(train_df, PHASE2B_FEATURES, dist_f_median, sp_rank_median)
    ho_p2b = apply_fillna(hold_df,  PHASE2B_FEATURES, dist_f_median, sp_rank_median)

    X_tr_p2b = tr_p2b[PHASE2B_FEATURES].values
    X_ho_p2b = ho_p2b[PHASE2B_FEATURES].values

    if not dry_run:
        print("\nFitting sqpe_v18_phase2b_candidate (n_estimators=300) ...")
        p2b_model = CalibratedClassifierCV(
            GradientBoostingClassifier(**GBM_PARAMS),
            cv=3, method="isotonic",
        )
        p2b_model.fit(X_tr_p2b, y_tr)
        ho_p2b["_prob"] = p2b_model.predict_proba(X_ho_p2b)[:, 1]
    else:
        print("\n[dry-run] Skipping model fit for sqpe_v18_phase2b_candidate")
        ho_p2b["_prob"] = 0.1

    metrics_p2b = eval_report(ho_p2b, "_prob", "sqpe_v18_phase2b_candidate holdout")
    save_model(
        p2b_model if not dry_run else None,
        PHASE2B_FEATURES, metrics_p2b, "sqpe_v18_phase2b_candidate",
        len(tr_p2b), len(ho_p2b),
        ho_p2b["race_id"].nunique(), float(y_ho.mean()),
        dry_run,
    )

    print("\nDone.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true",
                        help="Load data and show split stats, skip model fit and file writes")
    parser.add_argument("--skip-challenger", action="store_true",
                        help="Train clean model only, skip SP challenger")
    args = parser.parse_args()
    os.chdir(os.path.dirname(os.path.abspath(__file__)) + "/../..")
    main(dry_run=args.dry_run, skip_challenger=args.skip_challenger)
