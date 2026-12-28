# GitNexus audit of velo-oracle-prime — 2026-12-23

GitNexus CLI 1.6.11, commit 1a115fc0. Python files: 1577. Graph file-edges: 1402 (IMPORTS+CALLS). Text-launch edges the graph cannot see: 872. History window: since 2026-01-01.

## A. What is live (reachable from the production entry points)

| entry point (Railway) | what runs it |
|---|---|
| `scripts/ops/rp_cloud_raceday.py` | velo-rp-capture cron 07:00 (+ velo-prime-scoring, no cron) |
| `scripts/ops/rp_cloud_eod.py` | velo-results-sigma cron 21:00 |
| `scripts/ops/formfav_live_worker.py` | velo-formfav-live (always on) |
| `scripts/ops/run_formfav_uk_enhanced_shadow.py` | velo-formfav-uk-shadow cron 08:30 |
| `app/main.py` | velo-oracle + velo-oracle-prime web (dashboard/API) |
| `workers/daily_pipeline.py` | velo-daily-ingestion (no schedule) |

- Reachable using graph edges only: **123** files.
- Reachable once subprocess/path-literal launches are added: **227** files (104 files, 45% of the live set, are invisible to a plain code graph).
- Of the live set, **2** are reachable ONLY through a bare file-name match (weakest signal: a name in an error message or help string matches too). Verify these by reading before relying on them.
  - `archive/dead_scripts/ingest_spotlight_pdf.py`
  - `scripts/audit/build_policy_lane_ledger.py`
- Plus laptop-only orchestrators (run_full_raceday*.py): +0 files.

| class | files | share |
|---|---|---|
| UNPLUGGED | 588 | 37% |
| TEST | 261 | 16% |
| LIVE | 227 | 14% |
| ARCHIVE_DOCS_RESEARCH | 206 | 13% |
| TEST_ONLY | 200 | 12% |
| DOC_REFERENCED_MANUAL | 95 | 6% |

Per folder:

| folder | LIVE | LAPTOP_ONLY | TEST_ONLY | UNPLUGGED | ARCHIVE/DOCS/RESEARCH | TEST |
|---|---|---|---|---|---|---|
| scripts | 125 | 0 | 76 | 333 | 0 | 0 |
| tests | 0 | 0 | 0 | 0 | 0 | 261 |
| src | 60 | 0 | 26 | 120 | 0 | 0 |
| app | 21 | 0 | 69 | 61 | 0 | 0 |
| archive | 1 | 0 | 0 | 0 | 184 | 0 |
| workers | 11 | 0 | 10 | 40 | 0 | 0 |
| new_build_velo | 9 | 0 | 10 | 1 | 0 | 0 |
| data | 0 | 0 | 0 | 8 | 0 | 0 |
| research | 0 | 0 | 0 | 0 | 11 | 0 |
| hackathon | 0 | 0 | 0 | 10 | 0 | 0 |

## B. Unplugged: nothing launches, imports or calls these (588 files, 111724 lines)

Largest, with days since last edit:

| lines | days | file |
|---|---|---|
| 966 | 18 | `scripts/audit/build_unified_evidence_corpus.py` |
| 901 | 14 | `scripts/ops/chat_qwen.py` |
| 874 | 217 | `scripts/audit/run_velo_unified_evidence_audit.py` |
| 874 | 18 | `scripts/backtest/train_sqpe_v17.py` |
| 845 | 18 | `scripts/audit/cashrun_results_audit.py` |
| 822 | 18 | `workers/ingestion_scheduler.py` |
| 797 | 18 | `scripts/ops/parse_rp_course_profiles.py` |
| 736 | 18 | `scripts/audit/build_industry_selection_league.py` |
| 724 | 166 | `scripts/ops/build_vcp03_day2_docket.py` |
| 714 | 18 | `scripts/audit/sentient_loop_forensic_audit.py` |
| 704 | 217 | `scripts/audit/place_frame_economics_audit.py` |
| 699 | 217 | `scripts/audit/place_economics_audit.py` |
| 692 | 18 | `scripts/backfill_rpdc_historical_local.py` |
| 690 | 18 | `scripts/audit/sqpe_alone_control_audit.py` |
| 674 | 18 | `src/features/armory_v11.py` |
| 672 | 18 | `scripts/audit/sentient_loop_post_repair_audit.py` |
| 669 | 199 | `scripts/audit_international_prerace_arena_v2.py` |
| 651 | 999 | `src/ml/ml_engine.py` |
| 647 | 18 | `scripts/audit/acca_detector.py` |
| 645 | 192 | `scripts/ops/extract_bha_population_stats.py` |
| 636 | 199 | `scripts/audit_international_prerace_arena_v1.py` |
| 629 | 18 | `src/features/builder_v11.py` |
| 623 | 12 | `app/velo_v12_intent_stack.py` |
| 623 | 217 | `scripts/backtest/live_sidecar_confluence_audit.py` |
| 581 | 199 | `scripts/ops/new_build_core_v0_proof_pack.py` |

Built or edited in the last 45 days but still unplugged (new features nobody wired in):

| days | lines | file |
|---|---|---|
| 6 | 143 | `scripts/ops/backfill_dec_learning_events.py` |
| 9 | 236 | `scripts/research/evaluate_factual_family_challenger.py` |
| 10 | 492 | `scripts/ops/build_race_attribution.py` |
| 10 | 116 | `scripts/ops/ingest_attribution_to_supabase.py` |
| 10 | 377 | `scripts/ops/retrain_sqpe_clean.py` |
| 12 | 226 | `app/ml/trainers/train_all_v14.py` |
| 12 | 192 | `app/ml/trainers/train_sqpe_v14.py` |
| 12 | 147 | `app/runtime/overrides.py` |
| 12 | 623 | `app/velo_v12_intent_stack.py` |
| 12 | 54 | `data/archive/research_artifacts/backups/rp_archive_supabase_load/reports_snapshot/build_regression_proof.py` |
| 12 | 424 | `workers/ingestion_spine/_parsers_base.py` |
| 12 | 263 | `workers/ingestion_spine/racingpost_pdf/parse_xx.py` |
| 14 | 901 | `scripts/ops/chat_qwen.py` |
| 18 | 230 | `database/import_data.py` |
| 18 | 251 | `scrapers/velo_scraper.py` |
| 18 | 141 | `scripts/analysis/g_mult_multidate_test.py` |
| 18 | 647 | `scripts/audit/acca_detector.py` |
| 18 | 187 | `scripts/audit/acca_results_audit.py` |
| 18 | 553 | `scripts/audit/audit_hfs_signal_integrity.py` |
| 18 | 339 | `scripts/audit/audit_historical_doctrine_features.py` |
| 18 | 529 | `scripts/audit/audit_live_weight_contract.py` |
| 18 | 388 | `scripts/audit/audit_sentient_daily_bridge.py` |
| 18 | 203 | `scripts/audit/aw_tier_a_forward_watch.py` |
| 18 | 736 | `scripts/audit/build_industry_selection_league.py` |
| 18 | 372 | `scripts/audit/build_named_lane_operator_card.py` |

### B2. The unplugged files by area and by age

| area | files | lines | edited <=45d | 46-180d | 181d+ | no 2026 edit |
|---|---|---|---|---|---|---|
| scripts/ops | 192 | 29143 | 50 | 13 | 129 | 0 |
| scripts/audit | 44 | 17386 | 27 | 1 | 16 | 0 |
| workers/ingestion_spine | 30 | 4809 | 2 | 0 | 28 | 0 |
| scripts/backtest | 15 | 4738 | 5 | 2 | 8 | 0 |
| src/v13 | 20 | 4164 | 0 | 0 | 19 | 1 |
| scripts/train | 23 | 3392 | 1 | 1 | 21 | 0 |
| src/modules | 10 | 2625 | 0 | 0 | 0 | 10 |
| src/agents | 8 | 2127 | 0 | 0 | 1 | 7 |
| src/features | 5 | 1921 | 2 | 0 | 0 | 3 |
| src/training | 6 | 1913 | 0 | 0 | 0 | 6 |
| scripts/research | 8 | 1342 | 8 | 0 | 0 | 0 |
| src/learning | 4 | 1139 | 0 | 0 | 0 | 4 |
| scripts/deployment | 3 | 1063 | 0 | 0 | 0 | 3 |
| src/data | 4 | 1062 | 1 | 0 | 0 | 3 |
| app/ml | 6 | 967 | 2 | 0 | 4 | 0 |
| workers/velo_vox | 5 | 879 | 1 | 0 | 4 | 0 |

All unplugged: 125 edited in the last 45 days, 23 in 46-180 days, 346 older, 94 untouched all year.

**Bulk edits inflate those ages.** Counting only focused commits (at most 20 files each): 235 unplugged files have at least one, 18 have three or more, 353 have none in the window.

## C. Left-behind experiments

- archive/docs/research Python: 206 files. Live files that import or launch something in them (should be none):
  - `app/main.py` -> `archive/dead_scripts/ingest_spotlight_pdf.py`  (file-name match only: probably a message, not a launch)
  - `app/main.py` -> `quarantine/app/ml/model_ops/loader.py`
  - `app/main.py` -> `quarantine/app/services/model_manager.py`
- Same file name in more than one place: 47 names, e.g. `cli.py` x4, `features.py` x4, `main.py` x4, `models.py` x4, `schema.py` x4, `metrics.py` x3, `model_registry.py` x3, `orchestrator.py` x3

## D. Hard-law checks, restricted to LIVE files


**Racing API (decommissioned): reads credentials or calls the host**: 5 live files

- `app/services/v17_feature_extractor.py` (4): `RACING_API_BASE = os.getenv("RACING_API_BASE_URL", "https://api.theracingapi.com/v1").rstrip("/")`
- `workers/velo_vox/agent_loop.py` (4): `_RAPI_USER = os.getenv("RACING_API_USERNAME", "")`
- `workers/velo_vox/evidence_builder.py` (4): `_RAPI_USER = os.getenv("RACING_API_USERNAME", "")`
- `workers/velo_vox/velo_vox_agent.py` (4): `rapi_user = os.getenv("RACING_API_USERNAME", "")`
- `scripts/ops/run_results_sigma.py` (3): `RACING_USER = os.getenv("RACING_API_USERNAME", "")`

**Telegram send**: 5 live files

- `app/main.py` (3, has a no-notify/no-telegram switch: NO): `f"https://api.telegram.org/bot{_TG_TOKEN}/sendMessage",`
- `scripts/ops/run_results_sigma.py` (2, has a no-notify/no-telegram switch: yes): `f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=body, headers={"Content-Type": "application/json"}`
- `scripts/ops/stages/stage_step7_exit.py` (2, has a no-notify/no-telegram switch: yes): `f"https://api.telegram.org/bot{token}/sendMessage",`
- `scripts/ops/velo_daily_run_truth_watchdog.py` (2, has a no-notify/no-telegram switch: yes): `f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",`
- `scripts/ops/velo_integrity_check.py` (2, has a no-notify/no-telegram switch: yes): `f"https://api.telegram.org/bot{token}/sendMessage",`

**gate bypass / override flag**: 2 live files

- `scripts/ops/run_full_raceday.py` (8): `"--allow-partial-formfav",`
- `scripts/ops/run_formfav_uk_enhanced_shadow.py` (1): `"Fix the gap, or rerun with --min-coverage 0 to accept partial enrichment.",`

## E. Deployed services that do not run `main`

| service | branch | start | exists on main? |
|---|---|---|---|
| velo-shadow-lab | shadow-lab | `scripts/shadow_lab.py` | NO |
| ingestion-spine (public HTTP) | feature/v10-launch | `workers/ingestion_spine (uvicorn)` | yes |
| velo-daily-ingestion | (none set) | `workers/daily_pipeline.py` | NO |

## F. Branches carrying work that is not on origin/main

98 branches have commits not on origin/main. Top 20 by size:

| commits ahead | last commit | branch |
|---|---|---|
| 42 | 2026-10-12 | `ops/monday-repair-20261012` |
| 40 | 2026-10-18 | `origin/research/evo2-challenger-lab` |
| 39 | 2026-10-11 | `ops/formfav-raceday-20261012` |
| 29 | 2026-10-17 | `fix/rp-session-alerting-and-venue-allowlist` |
| 28 | 2026-10-14 | `origin/fix/rp-session-alerting-and-venue-allowlist` |
| 25 | 2026-12-23 | `origin/fix/eod-learning-critical-chain-rebased` |
| 25 | 2026-12-23 | `fix/eod-learning-critical-chain-rebased` |
| 25 | 2026-10-18 | `research/evo2-challenger-lab` |
| 21 | 2026-10-04 | `origin/fix/railway-cloud-raceday-20261004` |
| 20 | 2026-12-23 | `fix/eod-learning-critical-chain` |
| 13 | 2026-12-23 | `recover/local-main-on-origin-20261223` |
| 13 | 2026-12-23 | `origin/recover/local-main-on-origin-20261223` |
| 13 | 2026-12-07 | `velorium/stabilization-rail` |
| 12 | 2026-12-04 | `origin/fix/bug-01-sr-denominator` |
| 12 | 2026-12-04 | `fix/bug-01-sr-denominator` |
| 11 | 2026-12-03 | `fix/bug-01-sr-denominator-local` |
| 10 | 2026-11-17 | `origin/audit/champion-intent-enrichment-wire-20261116` |
| 9 | 2026-12-04 | `fix/learning-settlement-rebase` |
| 8 | 2026-11-08 | `origin/merge/phase1-source-seal-20261107` |
| 7 | 2026-11-26 | `origin/fix/world-coverage-truth` |

## G. Live code with no test mentioning it

101 of 227 live files are not mentioned by any test (44%). Largest 20:

| lines | file |
|---|---|
| 986 | `scripts/ops/stages/helpers.py` |
| 766 | `workers/spotlight_parser.py` |
| 744 | `scripts/ops/racing_post_account_collector.py` |
| 686 | `workers/velo_vox/agent_loop.py` |
| 605 | `scripts/ops/build_innovation_protocol.py` |
| 605 | `scripts/ops/run_tri_lane_stress_test.py` |
| 585 | `scripts/ops/run_multimodel_sigma.py` |
| 577 | `scripts/ops/router_shadow_audit.py` |
| 540 | `src/velo/execution_bridge.py` |
| 509 | `scripts/audit/sidecar_stack_operator_card.py` |
| 503 | `archive/dead_scripts/ingest_spotlight_pdf.py` |
| 498 | `src/intelligence/nds.py` |
| 494 | `scripts/ops/run_execution_bridge_shadow.py` |
| 476 | `scripts/ops/nightly_eod_learning_runner.py` |
| 474 | `scripts/ops/build_racecard_merged_from_injection.py` |
| 462 | `workers/form_detailed_parser.py` |
| 456 | `scripts/ops/run_llm_intel_brief.py` |
| 454 | `src/rpd/rpdc_rules.py` |
| 452 | `workers/postdata_parser.py` |
| 439 | `src/preflight.py` |

## H. Imports in LIVE code that do not resolve to a file

| file | line | imports | at module level? |
|---|---|---|---|
| `app/main.py` | 4229 | `app.ml.model_ops.loader` | no (lazy: the feature cannot work) |
| `app/main.py` | 4126 | `app.services.model_manager` | no (lazy: the feature cannot work) |
| `app/main.py` | 2569 | `src.velo.rich_context_challenger_features_v3` | no (lazy: the feature cannot work) |
| `scripts/ops/nightly_eod_learning_runner.py` | 374 | `scripts.eod_result_study_layer` | no (lazy: the feature cannot work) |

Read each site: some have a deliberate fallback (an `except ImportError` branch), others silently fail.
