# Live Weight Contract Audit

- Audit date: `2026-12-22`
- Racecard source: `persisted_verdict_runtime_sample`
- Races traced: `22`
- Trace race: `Sedgefield 15:15:00 | 933781`

## Final Contract

| Signal | Declared weight | Passed into ensemble? | Non-null? | Changes VP? | Status |
|---|---:|---|---|---|---|
| sqpe_v17 | 0.45 | YES | YES | YES | LIVE_WEIGHTED |
| improvement_score | 0.12 | YES | YES | YES | LIVE_WEIGHTED |
| release_window_score | 0.0 | YES | YES | NO | STORED_ONLY |
| market_deception_score | 0.1 | YES | YES | YES | LIVE_WEIGHTED |
| place_prob | 0.08 | YES | YES | NO | BLOCKED |
| comment_intel_score | 0.0 | YES | YES | NO | STORED_ONLY |
| longshot_score | 0.07 | YES | YES | NO | BLOCKED |
| racing_api_enrichment_shadow_score |  | NO | NO | NO | SHADOW_ONLY |
| trainer/jockey/course/distance stats |  | NO | NO | NO | SHADOW_ONLY |

## Ablation Proof

| Component | Top before | Top after | Top prob delta | Max runner delta | Ranking changed |
|---|---|---|---:|---:|---|
| improvement_score | Sarah's Sister | Sarah's Sister | 0.0816 | 0.0816 | NO |
| release_window_score | Sarah's Sister | Sarah's Sister | 0.0 | 0.0 | NO |
| market_deception_score | Sarah's Sister | Sarah's Sister | 0.0242 | 0.0242 | NO |
| place_prob | Sarah's Sister | Sarah's Sister | 0.0 | 0.0 | NO |
| comment_intel_score | Sarah's Sister | Sarah's Sister | 0.0 | 0.0 | NO |
| longshot_score | Sarah's Sister | Sarah's Sister | 0.0 | 0.0 | NO |
