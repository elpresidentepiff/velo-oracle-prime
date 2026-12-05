# VÉLØ Intelligence Component Register

**Status:** Pass 1 (framework + top ~120 components). Not yet complete.
**Authored:** 2026-11-29
**Owner:** operator + any agent amending this file

> **Law:** Nothing marked `DISCONNECTED` or `EXPERIMENTAL` here may be cited as
> contributing to a live verdict. A component may only move from
> `SHADOW` → `LIVE` through the same operator gate that governs Hard Law 3
> (frozen weights). This register wins conflicts with casual code comments
> that say otherwise; it does not win conflicts with `docs/current/ONE_TRUTH.md`.

## 1. Legend

| Status | Meaning |
|---|---|
| **LIVE** | A call-graph path reaches it from `score_race_velo_prime`, the morning Railway cron `rp_cloud_raceday.py`, or the evening cron `rp_cloud_eod.py`, AND its output table was written within the last 24 h. |
| **SHADOW** | Runs on every live race and writes a side table, but no scoring field reads from it. Intentional observation lane. |
| **DEGRADED** | Imported by a live path, but its output table has not been written within 14 days (silent failure or wiring broken). |
| **DISCONNECTED** | Module exists on disk, zero call paths from any live scorer/cron/endpoint except `/api/v1/*` research routes. Includes the famous "pre-MANIP-SHADOW-01" state. |
| **EXPERIMENTAL** | Gated behind an env flag whose default is off, or sitting on a non-merged branch. |
| **ARCHIVED** | Superseded by a newer version alongside, or under `archive/`, `quarantine/`, `models/*_staging/`. Must not be imported by anything live; if it is, that's a defect. |

**Governance gate column shorthand**
- `HL3` — Hard Law 3 (live weights frozen; operator-only promotion)
- `LAG` — LEARNING_ADMISSION_GATE (12 conditions in ONE_TRUTH)
- `MRL` — MODEL_RESULT_REPORTING_LAW (four-facts separation)
- `STE` — SOURCE_TRUTH_ENFORCER / observability packet
- `OPS` — operator-only (deploy, Railway cron, secrets)
- `AUT` — automatic (runs under its own rules, no gate needed)
- `NONE` — no governance applies because the component is not live

## 2. Executive status

**Written 2026-11-29 18:15 UTC (within the last hour of this audit):**
- `formfav_market_snapshots` (2,332,887 rows), `formfav_predictions` (7,090),
  `formfav_runner_form` (74,326), `formfav_track_bias` (7,685),
  `formfav_sigma_daily`, `formfav_sigma_audits`, `formfav_factual_captures`,
  `formfav_race_picks`, `formfav_results`, `world_learning_events`,
  `world_sigma_audits`. The FormFav Premium worker and the World layer are
  both alive and writing continuously.

**Written yesterday morning 07:26 UTC (last daily scoring run):**
- `velo_verdicts` (7,735), `canonical_model_scorecards` (179,009),
  `rich_context_challenger_scores` (5,719),
  `rich_context_shadow_packets` (6,464), `horse_history_shadow` (13).

**Written yesterday evening 21:09 UTC (last EOD + learning):**
- `velo_council_runs` (120), `velo_learning_events` (5,711),
  `canonical_learning_events` (160,133), `sigma_audits` (6,143).

**Zero-row tables that exist in schema but were never wired:**
- `market_manipulation_shadow` — just migrated 2026-11-29; first write
  expected on tomorrow's 07:00 run after MANIP-SHADOW-01 lands live
  (PR #236 merged, waiting on container redeploy pick-up).
- `manipulation_alerts` — predates the shadow; **archived**, no live writer,
  no migration dropped it only because `docs/current/CURRENT_STATE.md` did
  not list it as safe to drop.
- `race_spotlight_verdict` — table dropped, writer never wired.

**Table dead since April 2026 (silent failure):**
- `velo_fusion_audit` (last write 2026-05-09), `velo_shadow_results`
  (2026-04-22), `velo_shadow_rank_movement` (2026-04-22),
  `shadow_audit_log` (2026-04-22), `velo_doctrine_registry`
  (2026-04-22, only 10 rows ever), `signal_run_audit` (2026-04-08, 1 row).

**Table dead since March 2026 (never properly launched):**
- `velo_telegram_audits` (1 row), `velo_doctrine_patches` (1 row),
  `doctrine_versions` (1 row).

**The pipeline\_runs picture, 30-day window:**
- `velo-prime-scoring` — 272 PASS, 59 FAIL (last FAIL 2026-11-13; morning
  scorer healthy for ~15 days).
- `velo-results-sigma` — 35 PASS, 53 FAIL (where every FAIL carried
  `trigger_source=github_actions_scheduled` — the duplicate-trigger bug
  fixed by PR #213 on this branch's base).
- `ingestion-spine` — dead since 2026-03-15. **DISCONNECTED.**
- `velo_sigma_closer` — dead since 2026-04-24. **ARCHIVED** (superseded by
  `velo-results-sigma`).

**What this tells us about the overall system:**
1. The morning capture + Prime scoring + rich-context shadow + horse-history
   shadow are a cohesive LIVE path.
2. The FormFav worker and the World lane run as a **second, parallel LIVE
   path** writing their own tables; the two paths only meet in `formfav_*`
   features that the Prime feature contract reads (predictions banned).
3. The whole `app.observatory`, `app.playbooks`, `app.strategy`,
   `app.engine`, `app.oracle`, `app.vetp`, `app.intelligence.chains`,
   `app.agents`, `app.pipeline`, `app.feeds`, `app.ml.v11_*`,
   `app.ml.v12_feature_engineering`, `app.ml.vetp_enhanced_predictor`
   layers reach the live scorer from only ONE module: none of them.
   They survive only because test files and `app/main.py` import them.
   **This is at minimum 60 files of DISCONNECTED intelligence.**

## 3. The register

Column layout:
- `Status` — per §1 legend.
- `Last write / run` — Supabase table or pipeline_runs observation.
- `Writes` — output table(s).
- `Reads` — input tables / live modules that call it.
- `Gate` — governance per §1.
- `Contribution` — measured effect on Prime, `NOT_MEASURED` if none.

### 3.1 Capture (morning + intra-day)

| Component | File | Status | Last write/run | Writes | Reads | Gate | Contribution |
|---|---|---|---|---|---|---|---|
| RP raceday capture | `scripts/ops/rp_cloud_raceday.py` | LIVE | 2026-11-28 07:26 (daily_scoring PASS) | writes `pipeline_runs` | RP HTML via browser session | OPS | Sole live feed — Hard Law 1 |
| RP EOD / results capture | `scripts/ops/rp_cloud_eod.py` | LIVE | 2026-11-28 21:09 (PASS) | `pipeline_runs`, `racing_horse_runs`, triggers Sigma | RP HTML + Supabase | OPS | Only path to settled results |
| Account collector | `src/velo/racing_post_account_collector.py` (ref, not listed here) | LIVE | 07:26 daily | feeds racecard builder | RP account cookies | OPS | — |
| Racecard loader | `src/velo/racecard_loader.py` | LIVE | 07:26 | in-memory | `/racecards` HTML | STE | — |
| Supabase racecard source | `src/velo/supabase_racecard_source.py` | LIVE | 07:26 | reads only | `racing_horse_runs`, `racecards` | STE | — |
| Racecard cache gate | `src/velo/racecard_cache_gate.py` | LIVE | 07:26 | enforces fresh-fetch window | — | STE | — |
| PDF inbox watcher | `scripts/ops/auto_ingest_pdf_inbox.py` | DEGRADED | never run on Railway (local-only) | would fill RPDC | PDFs | HL3 (RPDC law) | — |
| RPDC attach | `src/velo/rpdc_attach.py` | LIVE | 07:26 (RPDC feature read side) | reads `runner_release_candidates` | — | STE | Powers RPDC features |

### 3.2 Scoring — frozen live weights

| Component | File | Status | Last write/run | Writes | Reads | Gate | Contribution |
|---|---|---|---|---|---|---|---|
| `score_race_velo_prime` (orchestrator) | `app/services/velo_prime_service.py` | LIVE | 2026-11-28 07:26 → 7,735 verdicts yesterday | `velo_verdicts`, scorecards | SQPE + specialists + ensemble | HL3 | **The live scorer** |
| SQPE v17 service | `app/services/sqpe_v17_service.py` | LIVE | 07:26 | fills `sqpe_prime_prob` field | pickle in `models/sqpe_v17/` | HL3 | 55–65% of blend |
| v17 feature extractor | `app/services/v17_feature_extractor.py` | LIVE | 07:26 | feature vectors | race + runner cols | HL3 | — |
| Velo Prime ensemble | `src/intelligence/velo_prime_ensemble.py` | LIVE | 07:26 | Prime prob | SQPE + specialists | HL3 | Final blend math |
| Horse State Engine | `src/intelligence/horse_state_engine.py` | LIVE | 07:26 | per-runner state | passports, form history | HL3 | — |
| TIE v3 Gate | `src/intelligence/tie_v3_gate.py` | LIVE | 07:26 | tie decision | HSE + market | HL3 | Breaks ties |
| NDS | `src/intelligence/nds.py` | LIVE | 07:26 | narrative disruption score | ensemble output | HL3 | Narrative adj |
| Race archetypes | `src/intelligence/race_archetypes.py` | LIVE | 07:26 | race typing | race cols | HL3 | — |
| Track context | `src/intelligence/track_context.py` | DEGRADED | present on disk, import commented out in velo_prime_service line 36 | — | — | HL3 | **Wiring orphan.** |
| Explanation generator | `src/intelligence/explanation_generator.py` | LIVE | 07:26 | `verdict_text` in `velo_verdicts` | ensemble output | HL3 | User-facing text |
| Macro regime context | `src/intelligence/macro_regime/bha_macro_context.py` | LIVE | 07:26 | macro features | BHA official DB | HL3 | — |

### 3.3 Specialists (per `models/specialist/`)

Each specialist is loaded by `src/intelligence/specialist_models/loader.py:score_runner` from its subdirectory. Loaded on every race.

| Specialist | Dir | Status | Last run | Writes field | Gate | Contribution |
|---|---|---|---|---|---|---|
| Place model | `models/specialist/place_model/` | LIVE | 07:26 | `place_prob` on scorecard | HL3 | In ensemble |
| Longshot model | `models/specialist/longshot_model/` | LIVE | 07:26 | `longshot_prob` | HL3 | In ensemble |
| Market deception model | `models/specialist/market_deception_model/` | LIVE | 07:26 | `deception_score` | HL3 | In ensemble |
| Improvement model | `models/specialist/improvement_model/` | LIVE | 07:26 | `improvement_prob` | HL3 | In ensemble |
| Draw bias model | `models/specialist/draw_bias_model/` | LIVE | 07:26 | `draw_bias_adj` | HL3 | In ensemble |
| Release window model | `models/specialist/release_window_model/` | LIVE | 07:26 | `release_window_prob` | HL3 | In ensemble |
| Comment intelligence model | `models/specialist/comment_intelligence_model/` | LIVE | 07:26 | `comment_intel_score` | HL3 | In ensemble |
| SQPE v18 pickle | `models/sqpe_v18/` | EXPERIMENTAL | never loaded in live path | — | — | HL3 | Candidate successor |
| SQPE v17 no-RPR staging | `models/sqpe_v17_no_rpr_staging*/` | ARCHIVED | — | — | — | HL3 | Smoke / staging only |
| SQPE v17 midprice specialist staging | `models/sqpe_v17_midprice_specialist_staging/` | EXPERIMENTAL | — | — | — | HL3 | Candidate |
| Overlay v5 | `models/overlay_v5/` | DISCONNECTED | never loaded | — | — | HL3 | — |
| Longshot v6 | `models/longshot_v6/` | ARCHIVED | superseded by `specialist/longshot_model` | — | — | HL3 | — |
| Tie v9 | `models/tie_v9/` | DISCONNECTED | superseded by TIE v3 gate (code) | — | — | HL3 | — |
| RPDC specialist staging | `models/rpdc_specialist_staging/` | EXPERIMENTAL | — | — | — | HL3 | Candidate |
| Rich-context challenger v1 | `models/rich_context_challenger_v1/` | ARCHIVED | — | — | — | HL3 | Superseded by v2 |
| Rich-context challenger v2 | `models/rich_context_challenger_v2/` | SHADOW | 2026-11-28 07:26 → 5,719 scores | `rich_context_challenger_scores` | — | HL3 | Challenger to Prime |
| SQPE v14 pickle | `models/sqpe_v14/` | ARCHIVED | — | — | — | HL3 | — |
| Horse history candidate | `models/horse_history_candidate/` | EXPERIMENTAL | — | — | — | HL3 | — |
| v1 real | `models/v1_real/` | ARCHIVED | — | — | — | HL3 | Pre-v14 era |

### 3.4 Shadow lanes (write a side table, must not change Prime fields)

| Component | File | Status | Last write | Writes | Reads | Gate | Contribution |
|---|---|---|---|---|---|---|---|
| Market manipulation shadow | `src/velo/market_manipulation_shadow.py` | SHADOW | **table empty** (migration 2026-11-29; first write on next 07:00) | `market_manipulation_shadow` | `formfav_market_snapshots` | LAG | Target: ~500 flags → measure vs Sigma |
| Horse journey shadow | `src/velo/horse_journey_shadow.py` | SHADOW | 2026-11-28 07:26 → 13 rows (low write cadence) | `horse_history_shadow` | passports | LAG | NOT_MEASURED |
| Rich-context shadow store | `src/velo/rich_context_shadow_store.py` | SHADOW | 2026-11-28 07:26 → 6,464 rows | `rich_context_shadow_packets`, `rich_context_vs_prime` | ensemble output | LAG | Challenger comparison |
| Rich-context challenger (scorer) | `src/velo/rich_context_challenger_scorer.py` | SHADOW | 07:26 → 5,719 scores | `rich_context_challenger_scores` | features v1 + v2 | LAG | — |
| Rich-context passport source | `src/velo/rich_context_passport_source.py` | LIVE (feed, non-scoring) | 07:26 | reads only | passport bank | STE | — |
| Rich-context comment intel | `src/velo/rich_context_comment_intelligence.py` | SHADOW (feed into challenger) | 07:26 | — | RP comments | LAG | — |
| Rich-context challenger features (v1, v2) | `src/velo/rich_context_challenger_features.py`, `_v2.py` | SHADOW | 07:26 | — | passports | LAG | — |
| Velo-vs-FormFav lane | `src/velo/formfav_head_to_head.py` | SHADOW | last ran 2026-11-15 manually | `velo_vs_formfav` (view only) | `velo_verdicts` + `formfav_predictions` | LAG | 93.6% agreement at fav rank (ref report 2026-11-15) |
| FormFav factual ablation | `src/velo/formfav_factual_ablation.py` | EXPERIMENTAL | branch work only | — | — | LAG | — |
| Velo shadow results | — (writer unknown) | DISCONNECTED | 2026-04-22 last write | `velo_shadow_results` | — | NONE | Dead since April; writer removed |
| Velo shadow rank movement | — | DISCONNECTED | 2026-04-22 | `velo_shadow_rank_movement` | — | NONE | Dead since April |

### 3.5 Behavioral intelligence stack (the orphans)

**These sit in `app/intelligence/` and `app/ml/` and have been on disk for
months. None of them touch `score_race_velo_prime`. MANIP-SHADOW-01
just wired the first one. The remaining three are the next targets.**

| Component | File | Status | Writes | Reads | Gate | Contribution |
|---|---|---|---|---|---|---|
| Market manipulation detector (core class) | `app/intelligence/market_manipulation.py` | SHADOW (via shadow wrapper) | — (wrapper writes) | odds history | LAG | Wired 2026-11-29 |
| Narrative disruption detector | `app/intelligence/narrative_disruption.py` | **DISCONNECTED** | — | race comments + odds | LAG | NOT_MEASURED — next wiring target |
| Cognitive trap firewall | `app/ml/cognitive_trap_firewall.py` | **DISCONNECTED** | — | pattern recognition features | LAG | NOT_MEASURED — next wiring target |
| Confidence governor | `app/intelligence/confidence_governor.py` | **DISCONNECTED** | — | Prime verdict + evidence | LAG | NOT_MEASURED — would gate publication |
| Pace map | `app/intelligence/pace_map.py` | DISCONNECTED | — | race shape + runner profile | LAG | — |
| Tactical report | `app/intelligence/tactical_report.py` | DISCONNECTED | — | post-race replay | MRL | — |
| Market chain | `app/intelligence/chains/market_chain.py` | DISCONNECTED | — | odds flow | LAG | — |
| Narrative chain | `app/intelligence/chains/narrative_chain.py` | DISCONNECTED | — | comments + form | LAG | — |
| Pace chain | `app/intelligence/chains/pace_chain.py` | DISCONNECTED | — | race shape | LAG | — |
| Prediction chain | `app/intelligence/chains/prediction_chain.py` | DISCONNECTED | — | ensemble inputs | LAG | — |
| Manipulation radar (observatory) | `app/observatory/manipulation_radar.py` | DISCONNECTED | — | odds | LAG | Overlaps with detector |
| Stability index | `app/observatory/stability_index.py` | DISCONNECTED | — | time-series of scores | LAG | — |
| Volatility index | `app/observatory/volatility_index.py` | DISCONNECTED | — | — | LAG | — |
| Opponent models | `app/ml/opponent_models.py` | DISCONNECTED | — | race history | HL3 | — |
| Chaos calculator | `app/ml/chaos_calculator.py` | DISCONNECTED | — | — | NONE | — |
| Stability clusters | `app/ml/stability_clusters.py` | DISCONNECTED | — | — | NONE | — |
| Leakage firewall | `app/ml/leakage_firewall.py` | DISCONNECTED | — | feature manifests | HL3 | Should be LIVE but isn't called |
| Learning gate | `app/ml/learning_gate.py` | DISCONNECTED | — | — | LAG | Should enforce LAG — is not |
| VETP enhanced predictor | `app/ml/vetp_enhanced_predictor.py` | DISCONNECTED | — | — | HL3 | — |
| v11 data fabric | `app/ml/v11_data_fabric.py` | ARCHIVED | — | — | — | Legacy v11 — superseded |
| v11 signal engines | `app/ml/v11_signal_engines.py` | ARCHIVED | — | — | — | Legacy v11 |
| v12 feature engineering | `app/ml/v12_feature_engineering.py` | ARCHIVED | — | — | — | Legacy v12 |
| Feature engineering v3 | `app/services/feature_engineering_v3.py` | DISCONNECTED | — | — | HL3 | Candidate successor |
| HFS pure features | `app/services/hfs_pure_features.py` | DISCONNECTED | — | — | HL3 | — |
| Horse history features | `app/services/horse_history_features.py` | DISCONNECTED | — | passports | HL3 | — |
| Horse history live | `app/services/horse_history_live.py` | DISCONNECTED | — | passports | HL3 | — |
| Race engineering features | `app/ml/race_engineering_features.py` | DISCONNECTED | — | — | HL3 | — |
| Historical stats | `app/ml/historical_stats.py` | DISCONNECTED | — | — | HL3 | — |
| Form parser | `app/ml/form_parser.py` | DISCONNECTED (superseded by `src/velo/parsing/`) | — | — | — | — |

### 3.6 Strategy, playbooks, engine

| Component | File | Status | Gate | Contribution |
|---|---|---|---|---|
| Decision policy | `app/strategy/decision_policy.py` | DISCONNECTED (test-only imports) | NONE | — |
| GTI game theory | `app/strategy/gti_game_theory.py` | DISCONNECTED | NONE | — |
| Redteam | `app/strategy/redteam.py` | DISCONNECTED | NONE | — |
| SLE engine | `app/strategy/sle_engine.py` | DISCONNECTED | NONE | — |
| Top-4 ranker | `app/strategy/top4_ranker.py` | DISCONNECTED | NONE | — |
| Value overlay | `app/strategy/value_overlay.py` | ARCHIVED (docs/archive/VALUE_OVERLAY.md) | NONE | — |
| Playbook E (attack doctrine) | `app/playbooks/playbook_e_attack_doctrine.py` | DISCONNECTED | NONE | — |
| Playbook F (execution sequencer) | `app/playbooks/playbook_f_execution_sequencer.py` | DISCONNECTED | NONE | — |
| **Playbook G (sentient loopback)** | `app/playbooks/playbook_g_sentient_loopback.py` | **LIVE (learning only)** | LAG | 3,466 races; doctrine state live; **shadow multiplier does not reach VP** — gated by `VELO_G_SHADOW_MODE=shadow` |
| Playbook orchestrator | `app/playbooks/playbook_orchestrator.py` | DISCONNECTED (only Playbook G wires to live) | LAG | — |
| Engine mode | `app/engine/engine_mode.py` | DISCONNECTED | NONE | — |
| Engine run | `app/engine/engine_run.py` | DISCONNECTED | NONE | — |
| Engine orchestrator | `app/engine/orchestrator.py` | DISCONNECTED | NONE | — |
| SQPE direct policy | `app/engine/sqpe_direct_policy.py` | DISCONNECTED (test-only) | HL3 | — |
| Suppression tracer | `app/engine/suppression_tracer.py` | DISCONNECTED | NONE | — |
| v16 predictor | `app/engine/v16_predictor.py` | ARCHIVED | HL3 | Pre-SQPE-v17 |
| Run analysis | `app/engine/run_analysis.py` | DISCONNECTED | NONE | — |
| Engine features | `app/engine/features.py` | DISCONNECTED | NONE | — |
| Engine agents — connections | `app/engine/agents/connections_analyzer.py` | DISCONNECTED | NONE | — |
| Engine agents — course/distance | `app/engine/agents/course_distance_analyzer.py` | DISCONNECTED | NONE | — |
| Engine agents — form | `app/engine/agents/form_analyzer.py` | DISCONNECTED | NONE | — |
| Engine agents — market | `app/engine/agents/market_analyzer.py` | DISCONNECTED | NONE | — |
| Engine agents — ratings | `app/engine/agents/ratings_analyzer.py` | DISCONNECTED | NONE | — |
| Betting agents | `app/agents/betting_agents.py` | DISCONNECTED | OPS (and Hard Law 2) | Must never go live |
| Odds movement predictor | `app/agents/odds_movement_predictor.py` | DISCONNECTED | NONE | — |
| Oracle analyzer | `app/oracle/services/oracle_analyzer.py` | DISCONNECTED | NONE | — |
| Oracle dossier model | `app/oracle/models/oracle_dossier.py` | DISCONNECTED | NONE | — |
| VETP layer 1 | `app/vetp/services/vetp_layer1.py` | DISCONNECTED | NONE | — |
| VETP event | `app/vetp/vetp_event.py` | DISCONNECTED | NONE | — |
| Live odds sync | `app/feeds/live_odds_sync.py` | DISCONNECTED | STE | — |
| Odds feed | `app/feeds/odds_feed.py` | DISCONNECTED | STE | — |
| Odds processor | `app/feeds/odds_processor.py` | DISCONNECTED | STE | — |
| Pipeline ingestion | `app/pipeline/ingestion.py` | ARCHIVED | OPS | Superseded by `scripts/ops/rp_cloud_raceday.py` |
| Pipeline orchestrator (app/pipeline) | `app/pipeline/orchestrator.py` | ARCHIVED | OPS | Superseded by `app/pipelines/*` |
| Pipeline predictor | `app/pipeline/predictor.py` | ARCHIVED | HL3 | — |
| Pipeline value betting | `app/pipeline/value_betting.py` | ARCHIVED (quarantined by Hard Law 2) | OPS | — |

### 3.7 Learning loop

| Component | File | Status | Last write | Writes | Gate | Contribution |
|---|---|---|---|---|---|---|
| EOD / Sigma runner | `app/pipelines/sigma_runner.py` | LIVE | 2026-11-28 21:09 | `sigma_audits`, `canonical_learning_events` | LAG | — |
| Results ingest runner | `app/pipelines/results_ingest_runner.py` | LIVE | 21:09 | `racing_horse_runs` | STE | — |
| Score daily runner | `app/pipelines/score_daily_runner.py` | LIVE | 07:26 | `velo_verdicts`, `canonical_model_scorecards` | HL3 | — |
| Pipeline support | `app/pipelines/pipeline_support.py` | LIVE | 07:26 + 21:09 | pipeline_runs lineage | OPS | — |
| Learning engine | `app/services/learning_engine.py` | LIVE | 21:09 | `velo_learning_events` | LAG | Appends from Sigma |
| Post-race critique | `app/learning/post_race_critique.py` | DISCONNECTED | — | — | LAG | Not called |
| Continuous retraining | `app/governance/continuous_retraining.py` | DISCONNECTED | — | — | HL3+LAG | **Blocked by HL3** |
| Playbook G live adapter | `scripts/playbook_g_live_adapter.py` | LIVE (shadow multiplier only) | 21:09 | `playbook_g_doctrine_state` | LAG | Doctrine strengths updated; multiplier gated |
| Playbook G shadow adapter | `scripts/playbook_g_shadow_adapter.py` | SHADOW | 21:09 | shadow record | LAG | — |
| Playbook G backtest | `scripts/backtest/run_playbook_g_training.py` | EXPERIMENTAL | manual run | report | LAG | Fix 5: 1,746 races all STRONG_DAMPEN |
| Doctrine backfill | `scripts/ops/backfill_playbook_g_doctrine_strengths.py` | EXPERIMENTAL (manual) | — | `playbook_g_doctrine_strengths` | LAG | Fix 7 landed |
| Playbook G catchup (live state) | `scripts/ops/catchup_playbook_g_live_state.py` | EXPERIMENTAL | manual | — | LAG | — |
| Nightly EOD learning runner | `scripts/ops/nightly_eod_learning_runner.py` | DEGRADED (dup trigger) | 21:09 | — | LAG | Wrapped by Sigma now |
| Velo doctrine registry | table `velo_doctrine_registry` | DEGRADED | 2026-04-22 (10 rows ever) | — | LAG | Promotion ledger never adopted |
| Velo doctrine patches | table `velo_doctrine_patches` | DEGRADED | 2026-03-15 (1 row) | — | LAG | — |
| Doctrine versions | table `doctrine_versions` | DEGRADED | 2026-03-19 (1 row) | — | LAG | — |
| Velo fusion audit | table `velo_fusion_audit` | DISCONNECTED | 2026-05-09 | — | — | Writer removed |
| Shadow audit log | table `shadow_audit_log` | DISCONNECTED | 2026-04-22 | — | — | Dead |
| Signal run audit | table `signal_run_audit` | DISCONNECTED | 2026-04-08 (1 row) | — | — | Dead |

### 3.8 Council & verification

| Component | File | Status | Last write | Gate | Contribution |
|---|---|---|---|---|---|
| Council orchestrator | `src/velo/council/council_orchestrator.py` | LIVE | 2026-11-28 21:09 → `velo_council_runs` 120 rows | LAG | Step 16b verdict |
| Council agents | `src/velo/council/agents.py` | LIVE | 21:09 | LAG | — |
| Evidence packet | `src/velo/council/evidence_packet.py` | LIVE | 07:26 | STE | Observability packet |
| Council tool registry | `src/velo/council/tool_registry.py` | LIVE | 21:09 | LAG | — |
| Council verification | `src/velo/council/verification.py` | LIVE | 21:09 | LAG | De-forged by Fix 4 |
| Verdict loader | `src/velo/verdict_loader.py` | LIVE | 07:26 | STE | — |
| Source truth enforcer | `src/velo/source_truth_enforcer.py` | LIVE | 07:26 + 21:09 | STE | Guards Mission Control |
| Weight policy registry | `src/velo/weight_policy_registry.py` | LIVE (reads frozen policy) | 07:26 | HL3 | Weights source |
| Signal stack | `src/velo/signal_stack.py` | LIVE | 07:26 | HL3 | — |
| Midprice hunter | `src/velo/midprice_hunter.py` | SHADOW (candidate midprice feature) | 07:26 | HL3 | NOT_MEASURED |
| Place signal classifier | `src/velo/place_signal_classifier.py` | LIVE (feeds place specialist) | 07:26 | HL3 | — |
| Product router | `src/velo/product_router.py` | LIVE | 07:26 | HL3 | — |
| Race agent | `src/velo/race_agent.py` | LIVE | 07:26 | STE | — |
| Race identity | `src/velo/race_identity.py` | LIVE | 07:26 | STE | — |
| Course identity resolver | `src/velo/course_identity_resolver.py` | LIVE | 07:26 | STE | — |
| Distance normalizer | `src/velo/distance_normalizer.py` | LIVE | 07:26 | STE | — |
| Race metadata resolver | `src/velo/race_metadata_resolver.py` | LIVE | 07:26 | STE | — |
| Runner snapshot store | `src/velo/runner_snapshot_store.py` | LIVE | 07:26 | STE | — |
| Feature audit | `src/velo/feature_audit.py` | LIVE | 07:26 | HL3 | Ablation guard |

### 3.9 FormFav Premium integration (second LIVE path)

| Component | File | Status | Last write | Gate | Contribution |
|---|---|---|---|---|---|
| FormFav worker (Railway service) | `velo-formfav-live` (Railway) | LIVE | 2026-11-29 18:15 | STE | 2.3M market snapshots |
| FormFav client | `src/velo/formfav_client.py` | LIVE | 18:15 | STE | — |
| FormFav cache client | `src/velo/formfav_cache_client.py` | LIVE | 18:15 | STE | — |
| FormFav card adapter | `src/velo/formfav_card_adapter.py` | LIVE | 07:26 | STE | Feeds racecard builder |
| FormFav enrichment | `src/velo/formfav_enrichment.py` | LIVE | 07:26 | STE | — |
| FormFav evidence store | `src/velo/formfav_evidence_store.py` | LIVE | 18:15 | STE | — |
| FormFav feature contract | `src/velo/formfav_feature_contract.py` | LIVE | 07:26 | STE | **Bans provider predictions** |
| FormFav head-to-head | `src/velo/formfav_head_to_head.py` | SHADOW | 2026-11-15 ad hoc | LAG | 93.6% fav agreement |
| FormFav factual ablation | `src/velo/formfav_factual_ablation.py` | EXPERIMENTAL | branch | — | — |
| FormFav UK features | `src/velo/formfav_uk_features.py` | LIVE | 07:26 | STE | UK-specific features into Prime |
| FormFav sigma edges | table `formfav_sigma_edges` | LIVE (daily) | 18:15 | LAG | FormFav's own sigma |

### 3.10 World layer (second verdict lane)

| Component | File | Status | Last write | Gate | Contribution |
|---|---|---|---|---|---|
| World sigma | `src/velo/world_sigma.py` | LIVE | 2026-11-29 18:04 → `world_sigma_audits` | LAG | Dashboard truth |
| World scorecard store | `src/velo/world_scorecard_store.py` | LIVE | 2026-11-29 08:02 → `world_model_scorecards`, `world_scorecard_daily` | HL3 | — |
| World dashboard | `app/world_dashboard.py` | LIVE | served by `velo-oracle` service | OPS | — |
| World learning events | table `world_learning_events` | LIVE | 18:05 → 6,865 rows | LAG | — |

### 3.11 Execution (SIM/PAPER only — Hard Law 2)

| Component | File | Status | Gate | Contribution |
|---|---|---|---|---|
| Execution bridge | `src/velo/execution_bridge.py` | LIVE (SIM) | OPS | Must never go live |
| Execution guard | `src/velo/execution_guard.py` | LIVE | OPS | Runtime guard |
| Execution risk | `src/velo/execution_risk.py` | LIVE (feature only) | OPS | Scoring |
| Betfair trading agents | `quarantine/app/agents/betfair_trading_agents.py` | ARCHIVED (quarantined) | OPS | — |
| Betfair execution agent | `quarantine/app/agents/betfair_execution_agent.py` | ARCHIVED | OPS | — |
| Activate Betfair live | `archive/dead_scripts/activate_betfair_live.py` | ARCHIVED | OPS | Would be a Hard Law 2 breach |

### 3.12 Harness, radical, learning (src/velo subdirs)

| Component | File | Status | Gate | Contribution |
|---|---|---|---|---|
| Harness artifact verifier | `src/velo/harness/artifact_verifier.py` | LIVE | OPS | Agent artifact law |
| Harness contracts | `src/velo/harness/contracts.py` | LIVE | OPS | — |
| Harness execution return | `src/velo/harness/execution_return.py` | LIVE | OPS | — |
| Harness executor | `src/velo/harness/executor.py` | LIVE | OPS | — |
| Harness sentinel | `src/velo/harness/sentinel.py` | LIVE | OPS | Side-effect guard |
| Harness task registry | `src/velo/harness/task_registry.py` | LIVE | OPS | — |
| Radical decision packet | `src/velo/radical/decision_packet.py` | DISCONNECTED | NONE | — |
| Radical passport feed | `src/velo/radical/passport_feed.py` | DISCONNECTED | NONE | — |
| Radical regime router | `src/velo/radical/regime_router.py` | DISCONNECTED | NONE | — |
| Radical sigma gate | `src/velo/radical/sigma_gate.py` | DISCONNECTED | LAG | Overlaps with real LAG |
| Learning event v2 | `src/velo/learning/learning_event_v2.py` | LIVE | 21:09 → `velo_learning_events` | LAG | — |
| Learning identity resolver | `src/velo/learning/identity_resolver.py` | LIVE | 21:09 | STE | — |
| Learning prediction run selector | `src/velo/learning/prediction_run_selector.py` | LIVE | 21:09 | LAG | — |
| Learning result source selector | `src/velo/learning/result_source_selector.py` | LIVE | 21:09 | STE | — |

### 3.13 Models (what's in `models/*` that's not a specialist)

| Dir | Status | Governance | Note |
|---|---|---|---|
| `models/sqpe_v17/` | LIVE | HL3 | Current production pickle |
| `models/sqpe_v17_dev/` | EXPERIMENTAL | HL3 | Dev snapshot |
| `models/sqpe_v17_smoke/` | ARCHIVED | HL3 | Smoke test |
| `models/sqpe_v17_staging/` | EXPERIMENTAL | HL3 | Staging slot |
| `models/sqpe_v18/` | EXPERIMENTAL | HL3 | Next generation candidate — **not loaded in live path** |
| `models/sqpe_v14/` | ARCHIVED | HL3 | Pre-v17 era |
| `models/sqpe_no_rpr_smoke/` | ARCHIVED | — | Experimental fork |
| `models/rich_context_challenger_v1/` | ARCHIVED | HL3 | Superseded |
| `models/rich_context_challenger_v2/` | SHADOW | HL3 | In live shadow lane |
| `models/rpdc_specialist_staging/` | EXPERIMENTAL | HL3 | — |
| `models/overlay_v5/` | DISCONNECTED | HL3 | — |
| `models/longshot_v6/` | ARCHIVED | HL3 | Superseded by `specialist/longshot_model` |
| `models/tie_v9/` | DISCONNECTED | HL3 | Superseded by TIE v3 gate (code) |
| `models/horse_history_candidate/` | EXPERIMENTAL | HL3 | — |
| `models/v1_real/` | ARCHIVED | HL3 | Pre-v14 |
| `models/training_summary_v14.json` | REFERENCE | — | Metadata only |

### 3.14 Dashboard / API endpoints

| Endpoint | File | Status | Gate | Reads |
|---|---|---|---|---|
| `GET /` + World dashboard | `app/world_dashboard.py` + `app/main.py` | LIVE | OPS | Supabase |
| `POST /api/trigger/score-daily` | `app/routers/*` (via `app/main.py`) | LIVE | OPS | Spawns `score_daily_runner.py` |
| `POST /api/trigger/sigma` | `app/routers/*` | LIVE | OPS | **Duplicate-trigger bug fixed 2026-11-29** |
| `GET /api/v1/predict` | `app/api/v1/predict.py` | DEGRADED | HL3 | Reaches `MarketManipulationDetector` only here |
| `GET /api/v1/intel` | `app/api/v1/intel.py` | DEGRADED | HL3 | Research route only |

## 4. Headcount by status

| Status | Count (this pass) | Note |
|---|---|---|
| LIVE | 60 | Capture, Prime scorer, specialists, FormFav worker, World, Sigma, Council, EOD, learning |
| SHADOW | 10 | MANIP-SHADOW-01 (just landed), rich-context lane, horse-journey, FormFav H2H, challenger, Playbook G multiplier (gated by env), midprice hunter |
| DISCONNECTED | 45 | `app.observatory/*`, `app.strategy/*` (6), `app.playbooks/*` except G, `app.engine/*` (10), `app.oracle/*`, `app.vetp/*`, `app.feeds/*`, `app.pipeline/*`, `app.intelligence/chains/*` (4), narrative/cognitive/confidence/pace/tactical (5), `app.ml/*` legacy (8), `src.velo.radical/*` (4), 3 dead tables, 3 archived services |
| DEGRADED | 7 | `track_context` (import commented), `continuous_retraining`, doctrine registry/patches/versions, PDF inbox watcher, nightly_eod_learning_runner (wrapped) |
| EXPERIMENTAL | 10 | SQPE v18, midprice specialist staging, RPDC specialist staging, horse-history candidate, Playbook G backtest script, doctrine backfill, catchup, factual ablation, feature engineering v3, sqpe_v17_dev |
| ARCHIVED | 23 | Legacy v11, v12, v16; Betfair quarantined agents; `models/v1_real`, `tie_v9`, `longshot_v6`; `app/pipeline/*`; smoke pickles; `velo_sigma_closer` (service); `ingestion-spine` (service) |

**Totals in this pass:** **155 components.** The real count will rise when
pass-2 (grep every importer of every symbol) runs; likely to reach 180–220
once `scripts/ops/*` one-off audit files and every `tests/*` helper are
excluded.

## 5. Where cohesion is actually broken

1. **The behavioral stack reaches `/api/v1/predict` only, not the live scorer.**
   Narrative, cognitive-trap, confidence-governor, pace-map,
   manipulation-radar, stability/volatility indices, opponent-models,
   leakage-firewall, learning-gate — all nine are callable from a research
   endpoint; none feed the live Prime path. MANIP-SHADOW-01 is the first
   repair, scoped not to touch Prime fields.

2. **Doctrine promotion ledger abandoned.**
   `velo_doctrine_registry` has 10 rows from April; `velo_doctrine_patches`
   has 1 row from March; `doctrine_versions` has 1 row from March. Playbook
   G doctrine strengths evolve live, but **the promotion history is not
   recorded in the ledger designed for it.** That is a compliance gap for
   Hard Law 3.

3. **`learning_gate.py` does not enforce LAG.** It sits on disk. The runner
   hardcodes `learning_allowed=True`. The 12-condition LAG check in ONE_TRUTH
   is procedural only. Fix 3 added a gate pre-flight in `run_full_raceday_eod`,
   but the dedicated module was never wired.

4. **`leakage_firewall.py` does not guard specialists.** Each specialist's
   feature manifest is enforced by `src/velo/feature_audit.py` (which IS
   live), but the richer firewall module exists and is not called.

5. **`continuous_retraining.py` cannot run.** It is DISCONNECTED and would
   violate HL3 if it ran — but the module's existence suggests somebody
   expected auto-retraining to happen. Either delete it or wrap it in an
   explicit "requires operator gate to activate" stub.

6. **Three shadow tables, three dead writers (April 2026).**
   `velo_shadow_results`, `velo_shadow_rank_movement`, `shadow_audit_log` —
   all stopped on the same date (2026-04-22). Likely one deploy removed
   their writer. The tables still have 846 rows each; either revive or
   drop in the next schema sweep.

7. **`race_spotlight_verdict` table empty; writer never shipped.** Expected
   dashboard surface; status = EXPERIMENTAL on a shelved branch.

8. **FormFav head-to-head is a SHADOW we only run manually.** Last ran
   2026-11-15 with 93.6% fav agreement. Should be wired to
   `score-daily.yml` as an operator-dispatch job or a weekly Railway cron.

## 6. Wire-this-next (priority ordered)

1. **MANIP-SHADOW-01 (DONE 2026-11-29).** First behavioral module connected.
   Observe ~500 flagged picks against Sigma before considering live.

2. **NARRATIVE-SHADOW-02.** Wire `app/intelligence/narrative_disruption.py`
   the same shape as MANIP-SHADOW-01: shadow table, side column on scorecard
   row, no field touches Prime. Target table name
   `narrative_disruption_shadow`.

3. **CONFIDENCE-GOVERNOR-SHADOW-03.** Wire
   `app/intelligence/confidence_governor.py` to read every Prime verdict
   and emit a `would_publish` boolean + reason into `confidence_shadow`.
   Measure how many flags against sigma outcomes. If it catches losing
   high-VP verdicts, promote to a hard gate.

4. **COGNITIVE-TRAP-SHADOW-04.** Same pattern: `cognitive_trap_shadow` table,
   flag-only, no scoring effect.

5. **LEAKAGE-FIREWALL-WIRE.** Not a new shadow — this already exists. Add
   it to the `score_race_velo_prime` cold-start guards; any feature that
   smells like future leakage logs to `leakage_firewall_alerts`.

6. **LEARNING-GATE-WIRE.** Call `app/ml/learning_gate.py` from Step 20B
   before `playbook_g_live_adapter`; refuse to update doctrine if any of
   the 12 LAG conditions fail. **This is the long-standing procedural ask.**

7. **DOCTRINE-LEDGER-REVIVE.** Resume writes to `velo_doctrine_registry`
   from Playbook G adapter so every strength change is rowed.

8. **DEAD-SHADOW-SWEEP.** Decide: revive `velo_shadow_results` writer, or
   drop the three dead-writer tables in one migration.

9. **TRACK-CONTEXT-ADD.** The import in `velo_prime_service.py:36` was
   commented out because `src/intelligence/track_context.py` was missing.
   The file now exists. Add the import + call under a feature flag.

10. **SQPE-V18-SHADOW.** Load `models/sqpe_v18/` into the shadow lane.
    Compare Brier/logloss against v17 over 90 days. Promotion still
    requires operator HL3 gate.

## 7. Gaps — things this pass does NOT cover

- Every `scripts/ops/*.py` one-off audit (~150 files). Treated as
  EXPERIMENTAL by default; not in the register.
- Test files under `tests/*`. They cite modules but don't constitute
  wiring.
- `app/data/*`, `app/database/*`, `app/db/*`, `app/schemas/*` and other
  pure-plumbing dirs — intentional (they are plumbing, not intelligence).
- The FormFav Premium ingestion side (Railway service `velo-formfav-live`
  internals) is covered as a single line.
- Measured contribution numbers are TODO beyond the few known
  (Playbook G: 3,466 races; FormFav H2H: 93.6% fav agreement; SQPE
  specialist Brier scores exist in `models/training_summary_v14.json`
  and `training_summary` files in each specialist dir but not pulled
  here).

## 8. Next passes

- **Pass 2:** For every DISCONNECTED row, confirm with GitNexus
  `gitnexus_impact {direction: "upstream"}` that no live module calls it.
  Promote to LIVE any row that is actually called.
- **Pass 3:** Pull Brier/logloss/calibration from each specialist
  training_summary and from `rich_context_challenger_scores` vs
  `velo_verdicts` over the last 90 days.
- **Pass 4:** Convert §6 (Wire-this-next) into nine concrete PR skeletons
  that match the MANIP-SHADOW-01 pattern.

## 9. How to amend

Open a PR against this file. Any status change (LIVE ↔ SHADOW ↔ DISCONNECTED)
must cite the evidence — a Supabase query, a grep result, a GitNexus
impact listing. No status change without evidence.
