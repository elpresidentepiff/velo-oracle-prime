# Test Spec: OR Post-Scorer Shadow — 5-8 SP Band

**Registered:** 2026-12-13  
**Status:** PRE-REGISTERED — no code written, no historical tuning  
**Operator sign-off required before any live use**

---

## Hypothesis

In settled MAIN_VELO_PRIME rank-1 picks with SP in [5, 8), the actual race winner has a higher official rating (OR) than VELO's pick in 61% of comparable cases (73/119 pairs with both OR values present). VELO's model (SQPE v17) includes `or_vs_field` and `or_num` as features, plus an `or_missing` flag, but its learned weight appears insufficient to overcome SP-derived features (`sp_dec`, `log_sp`, `implied_prob`, `sp_rank`, `is_fav` = 5 of the feature set). A post-score OR adjustment in this price band may improve rank-1 accuracy.

---

## Why post-score, not retrain

SQPE v17 is a frozen pickled ML model (`models/sqpe_v17/sqpe_v17.pkl`). Its internal feature weights cannot be changed without retraining. The frozen-model rule (CLAUDE.md hard law #3) prohibits live model promotion without operator gate. A post-score multiplier applied only in shadow allows the hypothesis to be tested against real future picks without touching the trained model.

---

## Proposed intervention

```
score_adjusted = sqpe_score * (1 + OR_BOOST * or_advantage)
```

Where:
- `OR_BOOST` = tunable constant (candidate: 0.10–0.25) — **fixed before first shadow run**
- `or_advantage` = (runner_or - field_median_or) / field_or_range, clipped to [-1, +1]
- Applied **only** when estimated pre-off SP is in [5, 8) using `captured_odds_dec` or `settled_sp_dec` on the scorer's own row — **never** the winner's eventual SP
- Applied **only** when runner has a non-null OR value; runners without OR are unaffected

---

## What must NOT be done

- Do not gate on winner_sp_dec (post-race, not available at scoring time)
- Do not use winner_or_rank from race_attribution (post-race)
- Do not retrain or modify sqpe_v17.pkl
- Do not promote this variant to live picks
- Do not tune OR_BOOST against the discovery cohort (422 both-missed races through Dec 12)

---

## Coverage gate: handicap classification

The original finding was hypothesised to be strongest in handicap races, but the official handicap ledger covers only 17 of 397 matched pairs. This gate is **unresolvable with current data** and must be treated as follows:

- Run the ablation across all race types
- Report results split by any available race-type proxy (class_num, pattern field if available)
- Do not filter to handicap-only; that filter is currently untestable at scale

---

## Evaluation dataset

**Training/discovery set (excluded from evaluation):** all settled MAIN_VELO_PRIME rank-1 picks with run_date ≤ 2026-12-12

**Evaluation set:** all settled MAIN_VELO_PRIME rank-1 picks with run_date ≥ 2026-12-13

Minimum evaluation size before reading results: **200 settled picks in the 5-8 SP band**. At the current ~14 picks/day in that band (estimated from 674 picks over ~6 months = ~3.7/day), this requires approximately 54 racing days — target first read date: approximately **2027-02-10**.

---

## Primary metric and pass criteria

| Metric | Baseline (3-5 SP) | Baseline (5-8 SP) | Required (5-8 SP) |
|---|---|---|---|
| Win% | 26.3% | 12.2% | ≥ 12.2% |
| Approx ROI | -1.9% | -29.0% | ≥ -20% |
| Rank-1 = winner | (baseline) | (baseline) | ≥ baseline + 2ppts |

Pass criteria:
1. 5-8 SP ROI improves by ≥ 8 percentage points vs baseline (-29%)
2. 3-5 SP ROI does not degrade by more than 2 percentage points vs baseline (-1.9%)
3. Win% in 5-8 SP band does not decrease

Failure on any criterion = shadow remains closed. No promotion.

---

## Controls

- Run baseline (unchanged MAIN_VELO_PRIME) and shadow variant in parallel every scoring day
- Record each shadow pick in a separate scorecard row (model_name: `OR_POSTSCORER_SHADOW_V1`, lane_name: `shadow_only`)
- Report denominator, coverage (% of shadow picks with non-null OR), and SP band distribution with each evaluation

---

## Data-side requirements before first shadow run (checked 2026-12-13)

1. **`captured_odds_dec` is NOT populated on any MAIN_VELO_PRIME rank-1 row (0/4,464 rows).** This is a hard blocker — the price-band gate cannot be applied using pre-off price. Resolution options: (a) populate `captured_odds_dec` going forward in the scoring pipeline, or (b) use `settled_sp_dec` as a post-hoc substitute (this introduces look-ahead but only for the SP gate, not the OR adjustment itself; document as a known caveat).

2. **OR coverage is partial:** Dec 1–12 check found 280/443 rank-1 picks (63%) with at least one OR captured before scorecard row recorded; 217/443 (49%) with ≥80% field coverage. Mean field coverage 72.4%. The NaN guard for thin fields is required before this variance is acceptable.

3. **`compute_or_advantage()` NaN guard** is source-code behavior — verify with a unit test, not database rows.

4. **Evaluation denominator correction:** The spec stated 3,881 settled picks. Actual counts: 2,683 rows with `settlement_status = 'SETTLED'`, 310 with `official_evaluation_eligible = true`. Reconcile the exact eligibility filter before the 200-pick threshold is meaningful. The 200-pick minimum applies to whichever definition is chosen — it is not yet reached.

## Open blockers (must resolve before shadow run)

- [ ] `captured_odds_dec` feed populated or substitute approach documented
- [ ] Eligibility filter definition locked (SETTLED vs official_evaluation_eligible)
- [ ] `compute_or_advantage()` unit test written and passing
- [ ] OR coverage confirmed ≥50% of field on a typical race day going forward

---

## Companion discovery threads (registered 2026-12-13)

These are hypothesis sources only. None are scoring changes. All use the 5-8 SP cohort as a question generator, not a tuning or validation set. Operational band defined from the model's own pre-off captured price (when available), not winner's settled SP.

### Thread 1 — Post-score suppression or component disagreement
**Hypothesis:** Some eventual winners have a reasonable SQPE v17 probability but lose rank after ensemble adjustments or gates. Compare all runners in each both-missed race using stored scores and tie-gate fields.  
**What's needed:** `canonical_model_scorecards` per-runner rows for all runners (not just rank-1) in the 422 target races.  
**Testable now:** Partially — scorecard has scores for all stored runners but may not cover the full field.  
**Falsifier:** Winners already weak in base SQPE, no meaningful post-score rank loss.

### Thread 2 — Self-relative mark and weight relief
**Hypothesis:** Useful signal is a horse's current mark relative to its own prior winning/placing marks, combined with carried weight — not raw OR. Build historical measures from `racing_horse_runs` using only pre-race runs, test out-of-time signal beyond OR + weight.  
**What's needed:** Per-horse prior form features built from `racing_horse_runs`.  
**Testable now:** Data exists but feature engineering required.  
**Falsifier:** Self-relative measures add no out-of-time signal once OR and weight are accounted for.

### Thread 3 — Race-regime calibration
**Hypothesis:** The 5-8 SP band -29% ROI is concentrated in specific race types, classes, field sizes, or surfaces. Pooled averages obscure this; within-regime comparison may show the problem is narrower than it appears.  
**What's needed:** `canonical_model_scorecards` with class/course/surface fields — already present.  
**Testable now:** YES — single Supabase query. No new data required.  
**Falsifier:** Performance drop is similar across regimes.

**Result (run 2026-12-13, settled SP band [5,8), n=489):**

| Segment | n | ROI |
|---|---|---|
| Flat | 361 | -17.3% |
| Hurdle | 83 | -50.6% |
| Chase | 33 | +83.3% |
| NH Flat | 9 | -100% |
| Unknown class | 110 | -46.4% |
| **Overall** | **489** | **-18.2%** |

The loss is **not uniform** — Hurdle is 3× worse than Flat. Chase is positive but n=33. Unknown-class rows (-46.4%, 22% of cohort) are a material contamination risk.

**Denominator note:** This run used `settled_sp_dec`; the spec's stated -29% used `sp_dec` (pre-race estimated). The ~11ppt difference is a measurement choice, not a data error. Decide which is canonical before the evaluation threshold is counted.

**Status:** Hurdle concentration is the clearest follow-up candidate. OR and regime threads are not yet convergent — reconcile the -29% denominator and investigate unknown-class rows first.

### Thread 5 — Jump-specific suitability
**Hypothesis:** The 5-8 SP hurdle misses are associated with limited hurdle experience, poor completion history, unsuitable distance/going, or trainer/jockey jump-race specialisation — signals not captured by OR or flat-race features.  
**What's needed:** Per-horse prior hurdle runs from `racing_horse_runs`, completion codes (falls, unseats, pull-ups), distance/going fit, trainer/jockey jump specialisation rates.  
**Testable now:** Partially — `racing_horse_runs` exists but completion-code reliability needs verification before falls/unseats are used as features.  
**Prerequisite:** Confirm position data reliably distinguishes falls, unseats, and pull-ups vs standard non-completions.  
**Falsifier:** Hurdle misses show no different completion/experience/suitability profile than hurdle wins.  
**Note:** Test only features available before the target race.

### Thread 4 — Price-timing mismatch
**Hypothesis:** Stale captured prices relative to market near the off make apparent band/value signals misleading.  
**Testable now:** NO — blocked until `captured_odds_dec` is populated.  
**Park until:** Pre-off price feed confirmed live.

---

## Sign-off checklist before any live use

- [ ] 200+ settled evaluation picks in 5-8 SP band
- [ ] All three pass criteria met
- [ ] Result reviewed and approved by operator
- [ ] No tuning of OR_BOOST against evaluation data at any point
- [ ] Supabase schema updated with new model/lane
