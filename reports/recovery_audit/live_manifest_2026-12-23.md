# Move manifest: what the LIVE code depends on (generated; do not edit by hand)

Derived from 227 live files (76750 lines). Static parse only: run-time-built names and dashboard-only settings are not visible here.

## 1. Environment variable names read by live code (values are never read)

| name | read by (count) | example files |
|---|---|---|
| `ANTHROPIC_API_KEY` | 1 | `openrouter_client.py` |
| `API_ENV` | 2 | `runtime_env.py`, `main.py` |
| `API_KEY` | 1 | `main.py` |
| `BETFAIR_MODE` | 3 | `main.py`, `run_execution_bridge_shadow.py`, `execution_bridge.py` |
| `DEEPSEEK_API_KEY` | 1 | `run_llm_intel_brief.py` |
| `DEEPSEEK_API_URL` | 1 | `run_llm_intel_brief.py` |
| `DEEPSEEK_MODEL` | 1 | `run_llm_intel_brief.py` |
| `ENV` | 2 | `runtime_env.py`, `main.py` |
| `EOD_CATCH_UP_DAYS` | 1 | `rp_cloud_eod.py` |
| `FORMFAV_API_BASE_URL` | 1 | `formfav_client.py` |
| `FORMFAV_API_KEY` | 3 | `formfav_live_worker.py`, `formfav_cache_client.py`, `formfav_client.py` |
| `FORMFAV_ENRICH_FROM_CACHE` | 1 | `formfav_cache_client.py` |
| `FORMFAV_FORM_REFRESH_SECONDS` | 1 | `formfav_live_worker.py` |
| `FORMFAV_GLOBAL_EOD` | 1 | `formfav_live_worker.py` |
| `FORMFAV_GLOBAL_EOD_DAYS_BACK` | 1 | `formfav_live_worker.py` |
| `FORMFAV_GLOBAL_EOD_START_HOUR_UTC` | 1 | `formfav_live_worker.py` |
| `FORMFAV_LIVE_COUNTRIES` | 1 | `formfav_live_worker.py` |
| `FORMFAV_LIVE_QUERY_TIMEZONE` | 1 | `formfav_live_worker.py` |
| `FORMFAV_MEETINGS_REFRESH_SECONDS` | 1 | `formfav_live_worker.py` |
| `FORMFAV_MIN_COVERAGE` | 1 | `run_formfav_uk_enhanced_shadow.py` |
| `FORMFAV_PREOFF_FORM_REFRESH_SECONDS` | 1 | `formfav_live_worker.py` |
| `FORMFAV_PREOFF_FORM_WINDOW_MIN` | 1 | `formfav_live_worker.py` |
| `FORMFAV_PRICE_LOOKAHEAD_MIN` | 1 | `formfav_live_worker.py` |
| `FORMFAV_RATE_LIMIT_BACKOFF_SECONDS` | 1 | `formfav_live_worker.py` |
| `FORMFAV_RESULT_INTERIM_REFRESH_SECONDS` | 1 | `formfav_live_worker.py` |
| `FORMFAV_RESULT_LOOKBACK_MIN` | 1 | `formfav_live_worker.py` |
| `FORMFAV_RESULT_PENDING_REFRESH_SECONDS` | 1 | `formfav_live_worker.py` |
| `FORMFAV_RESULT_REFRESH_SECONDS` | 1 | `formfav_live_worker.py` |
| `FORMFAV_WORKER_TICK_SECONDS` | 1 | `formfav_live_worker.py` |
| `GIT_COMMIT_SHA` | 1 | `stage_unhandled_exception.py` |
| `HH_FETCH_DEADLINE_SECONDS` | 1 | `horse_history_live.py` |
| `MAX_VOX_AGENTS` | 1 | `main.py` |
| `OPENROUTER_API_KEY` | 1 | `openrouter_client.py` |
| `OPENROUTER_MODEL` | 1 | `openrouter_client.py` |
| `OPENROUTER_SITE_NAME` | 1 | `openrouter_client.py` |
| `OPENROUTER_SITE_URL` | 1 | `openrouter_client.py` |
| `PIPELINE_RUN_ID` | 2 | `run_results_sigma.py`, `stage_pipeline_run.py` |
| `PORT` | 1 | `main.py` |
| `RACING_API_BASE_URL` | 4 | `v17_feature_extractor.py`, `agent_loop.py`, `evidence_builder.py` |
| `RACING_API_PASSWORD` | 5 | `v17_feature_extractor.py`, `run_results_sigma.py`, `agent_loop.py` |
| `RACING_API_USERNAME` | 5 | `v17_feature_extractor.py`, `run_results_sigma.py`, `agent_loop.py` |
| `RACING_POST_EMAIL` | 2 | `racing_post_account_collector.py`, `preflight.py` |
| `RACING_POST_PASSWORD` | 2 | `racing_post_account_collector.py`, `preflight.py` |
| `RAILWAY_ENVIRONMENT` | 3 | `runtime_env.py`, `main.py`, `run_results_sigma.py` |
| `RAILWAY_ENVIRONMENT_NAME` | 1 | `main.py` |
| `RAILWAY_GIT_COMMIT_SHA` | 4 | `runtime_env.py`, `main.py`, `recover_runner_snapshots_from_verdicts.py` |
| `RAILWAY_SERVICE_ID` | 1 | `main.py` |
| `RAILWAY_SERVICE_NAME` | 1 | `main.py` |
| `RAILWAY_SERVICE_VELO_ORACLE_URL` | 1 | `main.py` |
| `RP_CLOUD_CAPTURE_DELAY_SECONDS` | 2 | `rp_cloud_eod.py`, `rp_cloud_raceday.py` |
| `RP_EMAIL` | 4 | `fetch_rp_meeting_pdfs.py`, `racing_post_account_collector.py`, `rp_cloud_probe.py` |
| `RP_PASSWORD` | 4 | `fetch_rp_meeting_pdfs.py`, `racing_post_account_collector.py`, `rp_cloud_probe.py` |
| `SUPABASE_ACCESS_TOKEN` | 2 | `agent_loop.py`, `evidence_builder.py` |
| `SUPABASE_KEY` | 19 | `runtime_env.py`, `main.py`, `playbook_g_sentient_loopback.py` |
| `SUPABASE_SERVICE_KEY` | 34 | `runtime_env.py`, `main.py`, `playbook_g_sentient_loopback.py` |
| `SUPABASE_SERVICE_ROLE_KEY` | 41 | `runtime_env.py`, `main.py`, `playbook_g_sentient_loopback.py` |
| `SUPABASE_URL` | 46 | `runtime_env.py`, `main.py`, `playbook_g_sentient_loopback.py` |
| `TELEGRAM_BOT_TOKEN` | 7 | `runtime_env.py`, `main.py`, `run_prime_today.py` |
| `TELEGRAM_CHAT_ID` | 6 | `runtime_env.py`, `run_prime_today.py`, `run_results_sigma.py` |
| `TELEGRAM_VOX_TOKEN` | 1 | `velo_daily_run_truth_watchdog.py` |
| `TRIGGER_SCORE_SECRET` | 1 | `main.py` |
| `TRIGGER_SOURCE` | 2 | `run_results_sigma.py`, `stage_pipeline_run.py` |
| `VELO_AUTHORISED_RESCORE_REASON` | 1 | `rp_cloud_raceday.py` |
| `VELO_ENABLE_PLACE_SIGNAL_TELEGRAM` | 1 | `stage_step5_telegram.py` |
| `VELO_ENSEMBLE_POLICY` | 1 | `velo_prime_ensemble.py` |
| `VELO_ENSEMBLE_PROFILE` | 1 | `velo_prime_ensemble.py` |
| `VELO_EXECUTION_MODE` | 4 | `main.py`, `pipeline_support.py`, `run_execution_bridge_shadow.py` |
| `VELO_FORCE_CARD` | 1 | `racecard_cache_gate.py` |
| `VELO_G_SHADOW_MODE` | 3 | `main.py`, `pipeline_support.py`, `velo_prime_ensemble.py` |
| `VELO_MANIPULATION_SHADOW_ENABLED` | 1 | `market_manipulation_shadow.py` |
| `VELO_MANIPULATION_SHADOW_PERSIST` | 1 | `market_manipulation_shadow.py` |
| `VELO_PASSPORT_COVERAGE_MIN` | 1 | `check_scoring_readiness_gate.py` |
| `VELO_PDF_FETCH_SIGN_IN` | 1 | `fetch_rp_meeting_pdfs.py` |
| `VELO_PDF_INBOX` | 2 | `auto_ingest_pdf_inbox.py`, `fetch_rp_meeting_pdfs.py` |
| `VELO_RACECARD_SOURCE` | 1 | `racecard_loader.py` |
| `WHITELISTED_TELEGRAM_USERS` | 1 | `main.py` |
| `ZEP_API_KEY` | 1 | `zep_client.py` |
| `_ACTIVE_PIPELINE_RUN_ID` | 2 | `stage_db_init.py`, `stage_unhandled_exception.py` |
| `_ACTIVE_SIGMA_RUN_ID` | 1 | `run_results_sigma.py` |

## 2. Database tables mentioned by live code (56 of 243 tables in the project)

| table | files | example files |
|---|---|---|
| `runners` | 67 | `main.py`, `playbook_g_sentient_loopback.py`, `sqpe_v17_service.py` |
| `races` | 52 | `main.py`, `world_dashboard.py`, `ingest_spotlight_pdf.py` |
| `results` | 22 | `v17_feature_extractor.py`, `build_policy_lane_ledger.py`, `midprice_winner_delta.py` |
| `horses` | 21 | `main.py`, `ingest_spotlight_pdf.py`, `build_arrival_snapshot_packets.py` |
| `predictions` | 18 | `main.py`, `velo_prime_service.py`, `sidecar_stack_operator_card.py` |
| `racecards` | 12 | `current_card_feed.py`, `build_racing_post_racecard_url_list.py`, `check_scoring_readiness_gate.py` |
| `canonical_model_scorecards` | 7 | `main.py`, `world_dashboard.py`, `build_canonical_learning_events.py` |
| `pipeline_runs` | 7 | `main.py`, `rp_cloud_eod.py`, `run_full_raceday.py` |
| `courses` | 6 | `main.py`, `passport_bank.py`, `backfill_races_table.py` |
| `velo_verdicts` | 6 | `velo_prime_service.py`, `sidecar_stack_operator_card.py`, `build_canonical_model_scorecard.py` |
| `horse_profiles` | 5 | `build_rp_passport_bank_queue.py`, `new_build_horse_passports.py`, `parse_racing_post_account_capture.py` |
| `racing_horse_runs` | 5 | `horse_history_live.py`, `rich_context_history_provider.py`, `evaluate_horse_journey_matched_controls.py` |
| `new_build_horse_passports` | 4 | `cloud_state.py`, `persist_daily_artifacts.py`, `stage_rich_context_preload.py` |
| `canonical_learning_events` | 3 | `main.py`, `build_canonical_learning_events.py`, `new_build_dashboard_server.py` |
| `horse_history_shadow` | 3 | `horse_history_live.py`, `run_full_raceday.py`, `run_horse_history_shadow.py` |
| `selections` | 3 | `main.py`, `world_dashboard.py`, `run_place_stack_shadow.py` |
| `velo_report_artifacts` | 3 | `persist_daily_artifacts.py`, `rp_cloud_eod.py`, `velo_integrity_check.py` |
| `formfav_market_snapshots` | 2 | `formfav_live_worker.py`, `stage_formfav_price_bridge.py` |
| `formfav_predictions` | 2 | `formfav_global_eod.py`, `formfav_live_worker.py` |
| `formfav_races` | 2 | `formfav_live_worker.py`, `formfav_cache_client.py` |
| `formfav_results` | 2 | `formfav_global_eod.py`, `formfav_live_worker.py` |
| `formfav_runner_form` | 2 | `formfav_live_worker.py`, `formfav_cache_client.py` |
| `formfav_track_bias` | 2 | `formfav_live_worker.py`, `formfav_cache_client.py` |
| `learned_patterns` | 2 | `playbook_g_sentient_loopback.py`, `run_results_sigma.py` |
| `market_manipulation_shadow` | 2 | `velo_prime_service.py`, `market_manipulation_shadow.py` |
| `official_handicap_ledger` | 2 | `stage_official_handicap_ledger.py`, `official_handicap_ledger.py` |
| `rich_context_shadow_packets` | 2 | `evaluate_horse_journey_matched_controls.py`, `rich_context_shadow_store.py` |
| `rp_arrival_snapshot_facts` | 2 | `build_arrival_snapshot_packets.py`, `new_build_dashboard_server.py` |
| `runner_prediction_snapshots` | 2 | `sync_runner_snapshots_from_supabase.py`, `runner_snapshot_store.py` |
| `runner_release_candidates` | 2 | `build_rpdc_daily.py`, `evaluate_rpdc_tag_matched_controls.py` |
| `sources` | 2 | `passport_bank.py`, `build_rp_passport_bank_queue.py` |
| `velo_learning_events` | 2 | `persist_nightly_learning_events.py`, `velo_integrity_check.py` |
| `course_profiles` | 1 | `build_course_master.py` |
| `events` | 1 | `runtime_truth_support.py` |
| `formfav_factual_captures` | 1 | `formfav_cache_client.py` |
| `formfav_rich_context_manifests` | 1 | `stage_rich_context_preload.py` |
| `formfav_sigma_audits` | 1 | `formfav_global_eod.py` |
| `horse_comments` | 1 | `spotlight_parser.py` |
| `horse_distance_time_analysis` | 1 | `velo_prime_service.py` |
| `horse_racecard_history` | 1 | `velo_prime_service.py` |
| `import_batches` | 1 | `security_validator.py` |
| `official_handicap_ledger_reports` | 1 | `official_handicap_ledger.py` |
| `race_truth_audits` | 1 | `main.py` |
| `raceform` | 1 | `horse_history_live.py` |
| `rich_context_challenger_scores` | 1 | `rich_context_challenger_scorer.py` |
| `runner_derived_features` | 1 | `velo_prime_service.py` |
| `runner_race_facts` | 1 | `security_validator.py` |
| `runner_results` | 1 | `security_validator.py` |
| `sigma_audits` | 1 | `velo_integrity_check.py` |
| `today_rpdc_tags` | 1 | `evaluate_rpdc_tag_matched_controls.py` |
| `trainer_course_analysis` | 1 | `velo_prime_service.py` |
| `trainer_distance_analysis` | 1 | `velo_prime_service.py` |
| `trigger_reject_events` | 1 | `main.py` |
| `velo_council_runs` | 1 | `persist_daily_artifacts.py` |
| `velo_mission_control` | 1 | `persist_daily_artifacts.py` |
| `velo_model_comparison_ledger` | 1 | `persist_daily_artifacts.py` |

## 3. Outside hosts named in live code

| host | files |
|---|---|
| `api.deepseek.com` | 1 |
| `api.formfav.com` | 1 |
| `api.supabase.com` | 2 |
| `api.telegram.org` | 5 |
| `api.theracingapi.com` | 5 |
| `openrouter.ai` | 2 |
| `velo-oracle-production.up.railway.app` | 1 |
| `velo-oracle.app` | 1 |
| `www.racingpost.com` | 7 |

## 4. Model and artifact files reachable from live code, by folder

A folder name in a live file's string literal counts as a reference to the model files inside it. The per-file list is in the CSV.

| folder | model files | size | all present |
|---|---|---|---|
| `models/horse_history_candidate` | 1 | 1.0 MB | yes |
| `models/radical_sigma_gate_staging` | 1 | 0.0 MB | yes |
| `models/rich_context_challenger_v1` | 1 | 0.0 MB | yes |
| `models/rich_context_challenger_v2` | 1 | 0.0 MB | yes |
| `models/shadow/model_arena` | 6 | 3.5 MB | yes |
| `models/shadow/model_arena/ablation` | 18 | 9.4 MB | yes |
| `models/shadow/model_arena_v2` | 90 | 33.6 MB | yes |
| `models/specialist/comment_intelligence_model` | 1 | 2.1 MB | yes |
| `models/specialist/draw_bias_model` | 1 | 1.9 MB | yes |
| `models/specialist/improvement_model` | 1 | 2.1 MB | yes |
| `models/specialist/longshot_model` | 1 | 2.0 MB | yes |
| `models/specialist/market_deception_model` | 1 | 2.1 MB | yes |
| `models/specialist/place_model` | 1 | 2.2 MB | yes |
| `models/specialist/release_window_model` | 1 | 2.1 MB | yes |
| `models/sqpe_no_rpr_smoke` | 1 | 6.0 MB | yes |
| `models/sqpe_v17` | 2 | 13.1 MB | yes |
| `models/sqpe_v17_dev` | 1 | 2.3 MB | yes |
| `models/sqpe_v17_midprice_specialist_staging` | 1 | 5.9 MB | yes |
| `models/sqpe_v17_no_rpr_staging` | 1 | 6.0 MB | yes |
| `models/sqpe_v17_no_rpr_staging_20260619_sample_smoke` | 1 | 6.0 MB | yes |
| `models/sqpe_v17_smoke` | 1 | 5.7 MB | yes |
| `models/sqpe_v17_staging` | 1 | 6.6 MB | yes |
| `models/sqpe_v18_clean` | 1 | 3.6 MB | yes |
| `models/sqpe_v18_sp_challenger` | 1 | 3.2 MB | yes |

Total: 136 files, 120.2 MB.

## 5. Live files by area and role


### scripts/ops (119 files, 38162 lines)

- `scripts/ops/auto_ingest_pdf_inbox.py`: Auto-ingest RP ratings-sheet PDFs from the operator's inbox folder.
- `scripts/ops/backfill_races_table.py`: Backfill Supabase `races` metadata table from a captured racecard_injection.json.
- `scripts/ops/bounded_subprocess.py`: Run one pipeline step with a time limit that also stops everything the step started.
- `scripts/ops/build_arrival_snapshot_packets.py`: Step 5.55 — Build Horse Arrival Snapshot packets from racecard_merged Spotlight text.
- `scripts/ops/build_canonical_learning_events.py`: build_canonical_learning_events.py Derives canonical learning events from public.canonical_model_scorecards ONLY (Supabase, read-only for th
- `scripts/ops/build_canonical_model_scorecard.py`: build_canonical_model_scorecard.py Read-only canonical model scorecard builder.
- `scripts/ops/build_course_master.py`: Build the VÉLØ Course Master.
- `scripts/ops/build_current_card_intent_features.py`: Build current-card Intent Layer features for a single race day.
- `scripts/ops/build_deep_race_agent_v1.py`: Deep Race Agent V1 - paper-only analyst layer.
- `scripts/ops/build_formfav_factual_ablation.py`: Write the daily FormFav factual-lane report from immutable packets only.
- `scripts/ops/build_horse_journey_cumulative_scorecard.py`: Aggregate immutable daily Horse Journey matched-control reports.
- `scripts/ops/build_innovation_protocol.py`: build_innovation_protocol.py ============================= Builds and maintains the deduplicated Innovation Protocol dataset.
- `scripts/ops/build_intent_shadow_scorecard.py`: Score a current card with the CHAMPION_INTENT_SHADOW model — shadow only.
- `scripts/ops/build_old_velo_three_option_card.py`: (no docstring)
- `scripts/ops/build_racecard_merged_from_injection.py`: Build data/racecard_merged/racecard_{VENUE}_{date}.json files from the racing_post_account_parsed injection JSON.
- `scripts/ops/build_racing_post_racecard_url_list.py`: Build Racing Post racecard URL lists from a local captured racecards index.
- `scripts/ops/build_rp_passport_bank_queue.py`: Build a Racing Post Passport Bank scrape queue from local archive artifacts.
- `scripts/ops/build_rp_results_url_list.py`: Build a Racing Post results URL list from an existing racecard capture manifest.
- `scripts/ops/build_rpdc_daily.py`: build_rpdc_daily.py -------------------- Computes RPDC release candidate tags for each horse in today's racecards and writes a single source
- `scripts/ops/build_rpdc_tag_cumulative_scorecard.py`: Build a cumulative, outcome-only RPDC tag matched-control scorecard.
- `scripts/ops/build_sigma_retrieval_corpus.py`: Build the shadow-only Sigma Retrieval Corpus V1.
- `scripts/ops/build_tri_lane_agent_review.py`: Build an agent-facing review board from Tri-Lane VÉLØ stress packets.
- `scripts/ops/build_vcp03_burn_in_log.py`: VCP-03 — Daily burn-in log updater.
- `scripts/ops/capture_index_headless.py`: Headless capture of RP racecards index + date page to get ALL UK venues.
- `scripts/ops/capture_rp_horse_form_api.py`: VÉLØ — Racing Post horse form capture (JSON API) ================================================= Replaces the HTML scrape of horse profile
- `scripts/ops/check_rp_session_health.py`: check_rp_session_health.py Lightweight live probe of the saved Racing Post browser profile's login state.
- `scripts/ops/check_scoring_readiness_gate.py`: VÉLØ Scoring Readiness Gate ============================ Hard precondition check: NOTHING scores for a race date until both of these are tru
- `scripts/ops/cloud_state.py`: Keep the state a race day builds on in Supabase, not on one machine's disk.
- `scripts/ops/dump_sigma_audits.py`: Dump sigma_audits from Supabase to data/sigma_audits_dump.json.
- `scripts/ops/eod_replay_hold.py`: Operator holds: don't replay affected EOD dates before an isolated review.
- `scripts/ops/evaluate_horse_journey_matched_controls.py`: Settle frozen Horse Journey tags against matched same-race controls.
- `scripts/ops/evaluate_old_velo_three_option_card.py`: ROLE-EVAL-01: dedicated evening evaluator for the Old VELO WIN/PLACE/LONGSHOT card.
- `scripts/ops/evaluate_rpdc_tag_matched_controls.py`: Evaluate daily RPDC tags against same-race, non-tagged controls.
- `scripts/ops/fetch_rp_meeting_pdfs.py`: fetch_rp_meeting_pdfs.py — download today's RP ratings-sheet PDFs.
- `scripts/ops/formfav_global_eod.py`: FormFav global end-of-day: settle results, then run shadow sigma.
- `scripts/ops/formfav_live_worker.py` **[production root]**: 24/7 FormFav ingestion worker for VÉLØ.
- `scripts/ops/formfav_readiness.py`: FormFav readiness gate: is the second source stored and fresh BEFORE RP lands?
- `scripts/ops/ingest_racecard_pdfs.py`: VÉLØ Unified Racecard PDF Ingestion Pipeline ============================================= Parses up to 7 Racing Post PDF types and merges t
- `scripts/ops/ingest_results_to_horse_runs.py`: ingest_results_to_horse_runs.py -------------------------------- Reads a results JSON file (data/results_YYYY-MM-DD.json) and upserts all ru
- `scripts/ops/model_suggestions_builder.py`: Model Suggestions builder — DASHBOARD-MODEL-SUGGESTIONS-01.
- `scripts/ops/new_build_current_card_feed.py`: Build New Build current-card Passport Feed.
- `scripts/ops/new_build_dashboard_server.py`: new_build_dashboard_server.py DEPRECATED AS A STANDALONE SERVER (2026-07-08).
- `scripts/ops/new_build_decision_policy_run.py`: Run Decision Policy V1 against a dated New Build prediction file.
- `scripts/ops/new_build_horse_passports.py`: Build Horse Passport V1 from scraped RP form history and profile metadata.
- `scripts/ops/new_build_input_health.py`: Say whether the lanes that depend on the passport bank had the inputs they need today.
- `scripts/ops/new_build_paper_score_today.py`: Build New Build paper-only champion scores for current cards.
- `scripts/ops/new_build_two_lane_score.py`: new_build_two_lane_score.py Race-day two-lane paper scorer for a specific target date.
- `scripts/ops/nightly_eod_learning_runner.py`: VÉLØ Nightly EOD Learning Runner Records governed nightly outcome evidence without mutating a model.
- `scripts/ops/parse_racing_post_account_capture.py`: Parse VELO Racing Post account raw captures.
- `scripts/ops/parse_racing_post_racecard_capture.py`: Parse captured Racing Post racecard pages into VELO race-day injection JSON.
- `scripts/ops/parse_rp_form_history.py`: parse_rp_form_history.py ======================== Phase 1 — Race Shape Intelligence: Extract per-horse run history from already-captured Rac
- `scripts/ops/parse_rp_form_history_api.py`: VÉLØ — Parse RP horse form from the JSON API captures ====================================================== Reads what capture_rp_horse_for
- `scripts/ops/parse_rp_results_capture.py`: (no docstring)
- `scripts/ops/persist_canonical_model_scorecard.py`: persist_canonical_model_scorecard.py Idempotent upsert of a canonical_model_scorecard_{date}.csv into Supabase public.canonical_model_scorec
- `scripts/ops/persist_daily_artifacts.py`: persist_daily_artifacts.py Idempotent upserts of VELO data that until 2026-09-13 lived only as local files (operator-approved 2026-09-13).
- `scripts/ops/persist_nightly_learning_events.py`: persist_nightly_learning_events.py Idempotent upsert of the nightly EOD learning runner's events (data/nightly_eod_learning_events_YYYY_MM_D
- `scripts/ops/publish_daily_predictions_to_dashboard.py`: VELO Dashboard Daily Predictions Publisher V1 ============================================== Source priority: 1.
- `scripts/ops/racing_post_account_collector.py`: VELO Racing Post account collector.
- `scripts/ops/recover_runner_snapshots_from_verdicts.py`: Recover durable runner snapshots from an already-frozen Prime verdict.
- `scripts/ops/router_shadow_audit.py`: router_shadow_audit.py ======================= Execution Router Evidence Engine — shadow lane analysis only.
- `scripts/ops/rp_cloud_eod.py` **[production root]**: Cloud-owned Racing Post results capture and governed EOD handoff.
- `scripts/ops/rp_cloud_probe.py`: One-shot cloud probe: can Racing Post be logged into and captured from Railway?
- `scripts/ops/rp_cloud_raceday.py` **[production root]**: Cloud-owned Racing Post capture and governed race-day handoff.
- `scripts/ops/run_execution_bridge_shadow.py`: Run VeloExecutionBridge in shadow/paper mode for a given race date.
- `scripts/ops/run_formfav_uk_enhanced_shadow.py` **[production root]**: Build a UK/IRE FormFav-enhanced shadow feature card without touching Prime.
- `scripts/ops/run_full_raceday.py`: run_full_raceday.py — THE ONE COMMAND Runs THE_ONE_TRUTH.md Steps 1-9.6 in sequence: live RP racecard capture, parse/validate, RPDC, live sc
- `scripts/ops/run_full_raceday_eod.py`: run_full_raceday_eod.py — THE ONE EOD COMMAND Companion to run_full_raceday.py, which covers the morning half (Steps 1-9.6: capture, RPDC, l
- `scripts/ops/run_horse_history_shadow.py`: Horse-history candidate SHADOW.
- `scripts/ops/run_llm_intel_brief.py`: LLM Intelligence Brief — DeepSeek-powered operator briefs (shadow only).
- `scripts/ops/run_mds_heavy_shadow_today.py`: run_mds_heavy_shadow_today.py -- MDS-heavy blend shadow lane (operator-approved 2026-09-13).
- `scripts/ops/run_midprice_shadow_today.py`: Mid-Price Specialist Shadow Lane — daily paper scorer.
- `scripts/ops/run_multimodel_sigma.py`: Multi-Model Sigma — tracks Old VELO, No-RPR, and New Build independently.
- `scripts/ops/run_place_stack_shadow.py`: VÉLØ — Place stack shadow lane =============================== Settles the place signal stacks against results every night, with real place 
- `scripts/ops/run_prime_today.py`: VELO PRIME Race-Day Execution ============================== Canonical race-day chain using REAL PRIME scoring path.
- `scripts/ops/run_radical_shadow_today.py`: Run Radical Velo shadow decision packet for a race day.
- `scripts/ops/run_results_sigma.py`: VELO Results Reconciliation + Sigma Loop ========================================== Results workflow: WAIT -> FETCH RESULTS -> RECONCILE -> 
- `scripts/ops/run_tri_lane_stress_test.py`: Build a paper-only Tri-Lane VÉLØ stress-test packet.
- `scripts/ops/runtime_truth_support.py`: (no docstring)
- `scripts/ops/stages/helpers.py`: scripts/ops/stages/helpers.py Pure helper functions extracted from run_prime_today.py.
- `scripts/ops/stages/stage_db.py`: Extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_db_init.py`: (no docstring)
- `scripts/ops/stages/stage_feature_degradation_gate.py`: (no docstring)
- `scripts/ops/stages/stage_flatline_summary.py`: (no docstring)
- `scripts/ops/stages/stage_formfav_price_bridge.py`: FormFav price bridge — attaches live best_win/best_place and market_payload to runners.
- `scripts/ops/stages/stage_gate.py`: Extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_governed_card_summary.py`: (no docstring)
- `scripts/ops/stages/stage_governed_execution_router.py`: S23 — Governed execution router (per-race, called inside the scoring loop).
- `scripts/ops/stages/stage_handicapper_agent.py`: Stage S28b — Handicapper Agent classification.
- `scripts/ops/stages/stage_market_movement_features.py`: Market movement feature extraction from FormFav price histories.
- `scripts/ops/stages/stage_normalize_races.py`: (no docstring)
- `scripts/ops/stages/stage_official_handicap_ledger.py`: (no docstring)
- `scripts/ops/stages/stage_options.py`: Extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_pdf_intel_preload.py`: (no docstring)
- `scripts/ops/stages/stage_pipeline_run.py`: Extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_preflight_gate.py`: (no docstring)
- `scripts/ops/stages/stage_prime_scoring_loop.py`: (no docstring)
- `scripts/ops/stages/stage_racecard.py`: Extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_racecard_completeness_gate.py`: (no docstring)
- `scripts/ops/stages/stage_rich_context_overlay.py`: (no docstring)
- `scripts/ops/stages/stage_rich_context_preload.py`: (no docstring)
- `scripts/ops/stages/stage_rich_context_shadow_store.py`: (no docstring)
- `scripts/ops/stages/stage_scoring_readiness_gate.py`: (no docstring)
- `scripts/ops/stages/stage_source_truth_gate.py`: S17 — Source truth header + harness gate.
- `scripts/ops/stages/stage_step4_persist.py`: (no docstring)
- `scripts/ops/stages/stage_step5_telegram.py`: MAIN-01: Step 5 Telegram output — extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_step6_backup.py`: MAIN-02: Step 6 local backup + runner snapshots + timing audit — extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_step7_exit.py`: MAIN-03: Step 7 count verification + observability + exit paths — extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_telegram.py`: Extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_timer.py`: Extracted from run_prime_today.py by VELORIUM.
- `scripts/ops/stages/stage_unhandled_exception.py`: S33 — Unhandled-exception harness for the race-day entrypoint.
- `scripts/ops/sync_observability_from_supabase.py`: Read-only hydration of run-observability packets persisted by the Railway scorer.
- `scripts/ops/sync_runner_snapshots_from_supabase.py`: Read-only hydration of the latest durable runner snapshot batch.
- `scripts/ops/sync_verdicts_from_supabase.py`: Read-only hydration of the local VELO verdict archive from Supabase.
- `scripts/ops/update_mission_control.py`: Update Mission Control — read today's scoring artifacts and write data/mission_control/YYYY-MM-DD_mission_control.json + latest.json.
- `scripts/ops/validate_rp_injection.py`: Fail-closed validation for the exact Racing Post injection used that day.
- `scripts/ops/velo_daily_run_truth_watchdog.py`: Daily truth watchdog for VÉLØ scoring.
- `scripts/ops/velo_integrity_check.py`: VELO Pipeline Integrity Check ============================== Runs after pipeline completion.
- `scripts/ops/velo_session_start_check.py`: VÉLØ Session Start Check ========================= Implements VELO_SESSION_START_PROTOCOL_V1.
- `scripts/ops/write_velo_run_observability.py`: VÉLØ Run Observability Writer ============================== Implements VELO_OBSERVABILITY_CONTRACT_V1.

### src/velo (41 files, 9839 lines)

- `src/velo/council/agents.py`: VÉLØ LLM Council — real post-Sigma tribunal agents.
- `src/velo/council/council_orchestrator.py`: (no docstring)
- `src/velo/council/evidence_packet.py`: (no docstring)
- `src/velo/council/verification.py`: (no docstring)
- `src/velo/execution_bridge.py`: VeloExecutionBridge — Simulation / Paper Only ============================================== Reads VÉLØ's persisted verdicts and emits Execu
- `src/velo/feature_audit.py`: VÉLØ Feature Audit + Flatline Detector — Issue #85.
- `src/velo/formfav_cache_client.py`: FormFav client that reads what the live worker already stored in Supabase.
- `src/velo/formfav_client.py`: FormFav REST client for VÉLØ.
- `src/velo/formfav_enrichment.py`: Additive FormFav enrichment for existing VÉLØ racecards.
- `src/velo/formfav_evidence_store.py`: Append-only persistence for time-safe FormFav factual evidence.
- `src/velo/formfav_factual_ablation.py`: Truthful FormFav factual-lane readiness reports.
- `src/velo/formfav_feature_contract.py`: Time-safe FormFav factual feature contract for Rich Context challengers.
- `src/velo/formfav_uk_features.py`: UK/IRE FormFav shadow feature extraction for VÉLØ.
- `src/velo/handicapper_agent.py`: Handicapper Agent — per-runner intent classification.
- `src/velo/horse_journey_shadow.py`: Time-safe Horse Journey / Handicap Release evidence, shadow only.
- `src/velo/learning/result_source_selector.py`: Result-source selection adapter — LEARNING-LOOP-01A Phase 2, corrected per PR #147 REQUEST CHANGES (P0-2, P1 source-selector strengthening).
- `src/velo/market_manipulation_shadow.py`: Shadow lane: Market Manipulation Detector against pre-off market snapshots.
- `src/velo/midprice_hunter.py`: VÉLØ Mid-Price Hunter — SP 3.0–8.5 top-pick shadow suppressor.
- `src/velo/official_handicap_ledger.py`: Append-only, time-safe Official Handicap Ledger.
- `src/velo/place_signal_classifier.py`: Place Signal Classifier ======================== Classifies each VÉLØ top selection into an operator place signal stack.
- `src/velo/product_router.py`: (no docstring)
- `src/velo/race_identity.py`: Canonical race identity for FormFav-sourced (World / US) races.
- `src/velo/race_metadata_resolver.py`: Race Metadata Resolver ====================== Resolves course, off_time, race_name, and horse names for a race_id/horse_id using a priority 
- `src/velo/racecard_cache_gate.py`: VÉLØ Racecard Cache Completeness Gate.
- `src/velo/racecard_loader.py`: VÉLØ Racecard Loader — source-contract fix (Issue #83).
- `src/velo/radical/decision_packet.py`: Decision packet rendering for Radical Velo shadow mode.
- `src/velo/radical/passport_feed.py`: Passport feed attachment for Radical Velo shadow packets.
- `src/velo/radical/regime_router.py`: Evidence-based regime routing for Radical Velo shadow packets.
- `src/velo/radical/sigma_gate.py`: Sigma gate inference helpers for Radical Velo shadow mode.
- `src/velo/rich_context_challenger.py`: Frozen Rich Context shadow packets and fail-closed challenger scoring.
- `src/velo/rich_context_challenger_features.py`: The one feature vector both training and live scoring use, so they can never drift apart.
- `src/velo/rich_context_challenger_scorer.py`: Load the frozen, fitted Rich Context artifact and score a shadow packet.
- `src/velo/rich_context_comment_intelligence.py`: Time-safe Racing Post Spotlight facts for the Rich Context shadow lane.
- `src/velo/rich_context_passport_source.py`: Fail-closed factual passport evidence for the Rich Context shadow lane.
- `src/velo/rich_context_shadow_store.py`: Append-only persistence for Rich Context shadow evidence packets.
- `src/velo/rpdc_attach.py`: RPDC attach resolution — deterministic, never inventive.
- `src/velo/runner_snapshot_store.py`: VÉLØ Runner Snapshot Store — Issue #80.
- `src/velo/signal_stack.py`: VÉLØ Signal Stack — Issue #84.
- `src/velo/source_truth_enforcer.py`: VÉLØ Source Truth Enforcer =========================== Implements Layer 1 (Input Layer) of VELO_AGENT_HARNESS_DOCTRINE_V1.
- `src/velo/supabase_racecard_source.py`: Read canonical Racing Post racecards from Supabase for shadow consumers.
- `src/velo/verdict_loader.py`: Canonical verdict-loading module for VELO daily scripts.

### app/main.py (1 files, 4420 lines)

- `app/main.py` **[production root]**: VÉLØ Oracle - FastAPI Main Application Production-ready with CORS, health checks, and API routing

### app/services (7 files, 3277 lines)

- `app/services/horse_history_features.py`: Horse-history features, as of the race date.
- `app/services/horse_history_live.py`: Live history fetch for the horse-history shadow.
- `app/services/rich_context_history_provider.py`: Canonical, time-safe historical facts for the Rich Context shadow lane.
- `app/services/security_validator.py`: VELO Oracle - Security Validator ================================ Runs on startup to verify that the Supabase database hardening is still in
- `app/services/sqpe_v17_service.py`: SQPE v17 Service — Clean Loader Loads and executes the canonical SQPE v17 model.
- `app/services/v17_feature_extractor.py`: VÉLØ Oracle — v17 Doctrine Feature Extractor (live inference) ============================================================== Computes the 18
- `app/services/velo_prime_service.py`: VELO Prime Service ================== Canonical wire-in layer: Standard API racecard → VELO_PRIME_prob Calling contract: from app.services.v

### src/intelligence (9 files, 3046 lines)

- `src/intelligence/explanation_generator.py`: VÉLØ Race Voice — natural language explanation generator.
- `src/intelligence/horse_state_engine.py`: Horse State Engine ================== Computes a compact tagged state object for every runner before final decisioning.
- `src/intelligence/macro_regime/bha_macro_context.py`: BHA Macro Context — Phase B Provides structural racing context from the BHA Data Pack (2012-2024).
- `src/intelligence/nds.py`: NDS - Narrative Disruption Scan Purpose: Detect market misreads driven by hype, bias, or false narratives The NDS identifies when the market
- `src/intelligence/race_archetypes.py`: Race Archetype Classifier ========================= Layer 3 of the VÉLØ Organism.
- `src/intelligence/specialist_models/loader.py`: Specialist model loader — Phase C/D Loads trained specialist models from models/specialist/.
- `src/intelligence/tie_v3_gate.py`: TIE v3 — Trainer Intent Gate (Rule-Based Prototype) ===================================================== Phase 1 of the TIE v3 gate archite
- `src/intelligence/velo_prime_ensemble.py`: VELO_PRIME_prob — Phase D Meta-Ensemble Combines base SQPE v17 + specialist scores + macro regime context into a single final production pro
- `src/intelligence/zep_memory/zep_client.py`: VÉLØ Zep Cloud Memory Client Two roles: 1.

### scripts/audit (6 files, 1621 lines)

- `scripts/audit/build_policy_lane_ledger.py`: Build the New Build Decision Policy Lane Ledger.
- `scripts/audit/eod_result_study_layer.py`: VÉLØ EOD Result Study Layer Analyzes nightly learning outcomes and produces intelligence reports.
- `scripts/audit/midprice_winner_delta.py`: Mid-price top-vs-winner sidecar delta audit.
- `scripts/audit/run_velo_council.py`: Run VÉLØ LLM Council — post-Sigma nightly tribunal.
- `scripts/audit/sidecar_stack_operator_card.py`: Sidecar Stack Operator Card ============================ Generates a daily sidecar stack operator visibility card for the VÉLØ dashboard.
- `scripts/audit/vp30_operator_card.py`: VÉLØ Prime Operator Card ======================== Print VP30, MDS_HIGH, and Confluence suggestions for a given date with fully resolved race

### workers/velo_vox (4 files, 1366 lines)

- `workers/velo_vox/agent_loop.py`: VOX Agent Loop — full intelligence, Python-first architecture.
- `workers/velo_vox/evidence_builder.py`: Evidence Builder — gathers all deterministic intelligence for a race and packages it into a structured dict ready for VOX to narrate.
- `workers/velo_vox/providers/openrouter_client.py`: OpenRouter LLM Client — VÉLØ VOX Provider ========================================== Wraps the OpenRouter API (https://openrouter.ai) using 
- `workers/velo_vox/velo_vox_agent.py`: VÉLØ VOX — Briefing Agent Generates a full race-card intelligence briefing in Carlisle format.

### src/rpd (3 files, 1339 lines)

- `src/rpd/__init__.py`: VÉLØ RPD-C v2 — Runner Profile Designation (Chaos) Exports the RPDv2Engine and supporting types.
- `src/rpd/rpd_v2.py`: VÉLØ Oracle Prime — Phase 1: RPD-C v2 Calibration Engine ========================================================= Module: src/rpd/rpd_v2.py
- `src/rpd/rpdc_rules.py`: VÉLØ RPD-C Deterministic Tag Rules ==================================== Pure rules engine — no database, no LLM, no SQLite.

### new_build_velo/sigma_retrieval.py (1 files, 1171 lines)

- `new_build_velo/sigma_retrieval.py`: Shadow-only sigma retrieval corpus utilities.

### app/world_dashboard.py (1 files, 1052 lines)

- `app/world_dashboard.py`: Pure helpers for the world-day / VELO-vs-FormFav dashboard endpoints.

### new_build_velo/current_card_feed.py (1 files, 816 lines)

- `new_build_velo/current_card_feed.py`: Current-card Passport Feed for New Build VELO.

### workers/spotlight_parser.py (1 files, 766 lines)

- `workers/spotlight_parser.py`: VÉLØ PRIME — Spotlight Comment Parser ====================================== NLP extraction pass for per-horse spotlight comments.

### app/playbooks (1 files, 700 lines)

- `app/playbooks/playbook_g_sentient_loopback.py`: PLAYBOOK G — THE SENTIENT LOOPBACK ENGINE VÉLØ stops being a tool and becomes a self-reinforcing intelligence.

### new_build_velo/horse_passport.py (1 files, 634 lines)

- `new_build_velo/horse_passport.py`: horse_passport.py — Horse Passport V2 Shadow/archive only.

### new_build_velo/passport_bank.py (1 files, 612 lines)

- `new_build_velo/passport_bank.py`: Passport Bank coverage and feature bridge for New Build VELO.

### new_build_velo/paper_scorer.py (1 files, 580 lines)

- `new_build_velo/paper_scorer.py`: Paper-only champion scorer for New Build current cards.

### src/data (1 files, 571 lines)

- `src/data/supabase_client.py`: VÉLØ Oracle - Supabase Database Client ======================================== Provides Supabase connectivity for predictions, models, and 

### archive/dead_scripts (1 files, 503 lines)

- `archive/dead_scripts/ingest_spotlight_pdf.py`: VÉLØ Spotlight PDF Ingestion Pipeline ====================================== Parses Racing Post Spotlight PDFs (F_0016_XX files), extracts p

### workers/form_detailed_parser.py (1 files, 462 lines)

- `workers/form_detailed_parser.py`: VÉLØ O_0006 Form Detailed Parser ================================= Parses the Racing Post "form" PDF (O_0006_XX) which contains the richest 

### new_build_velo/spine.py (1 files, 457 lines)

- `new_build_velo/spine.py`: New Build VELO ingest/process/learn spine.

### workers/postdata_parser.py (1 files, 452 lines)

- `workers/postdata_parser.py`: VÉLØ F_0011 Postdata + Top Speed Summary Parser ================================================ Parses the Racing Post "postdata" PDF (F_00

### src/preflight.py (1 files, 439 lines)

- `src/preflight.py`: (no docstring)

### src/monitoring (1 files, 436 lines)

- `src/monitoring/evidently_monitor.py`: VÉLØ Oracle - Evidently AI Monitoring Integration Model drift detection and data quality monitoring

### workers/raceform_card_parser.py (1 files, 435 lines)

- `workers/raceform_card_parser.py`: VÉLØ F_0003 Raceform Card Parser ================================== Parses the F_0003 Raceform Card PDF.

### src/feature_engineering.py (1 files, 430 lines)

- `src/feature_engineering.py`: VÉLØ Feature Engineering Pipeline Extracts 61 features across 9 domains from race data.

### src/features (1 files, 338 lines)

- `src/features/feast_integration.py`: VÉLØ Oracle - Feast Feature Store Integration Provides production-grade feature management and serving

### workers/colour_card_parser.py (1 files, 313 lines)

- `workers/colour_card_parser.py`: VÉLØ Colour Card Parser — F_0012_XX ==================================== Parses the Racing Post Colour Card PDF (F_0012).

### workers/racing_api_normalizer.py (1 files, 303 lines)

- `workers/racing_api_normalizer.py`: Racing API Normalizer ===================== Single canonical bridge from raw Racing API Standard payloads into VÉLØ.

### src/modules (1 files, 292 lines)

- `src/modules/ssm.py`: VÉLØ v9.0++ CHAREX - SSM (Sectional Speed Matrix) Pace analysis engine that predicts race shape and identifies horses suited to the expected

### app/pipelines (4 files, 279 lines)

- `app/pipelines/pipeline_support.py`: Utility to generate and save pipeline run summary artifacts.
- `app/pipelines/results_ingest_runner.py`: Canonical pipeline wrapper for results ingestion.
- `app/pipelines/score_daily_runner.py`: Canonical pipeline wrapper for daily scoring.
- `app/pipelines/sigma_runner.py`: Canonical pipeline wrapper for Sigma reconciliation.

### app/routers (2 files, 277 lines)

- `app/routers/features.py`: Features API Router Provides endpoints for feature serving via Feast
- `app/routers/monitoring.py`: Monitoring API Router Provides endpoints for model monitoring via Evidently AI

### app/core (4 files, 273 lines)

- `app/core/config.py`: Core configuration management for VÉLØ Oracle API
- `app/core/mission_control_config.py`: Central configuration for Mission Control gate thresholds.
- `app/core/runtime_env.py`: (no docstring)
- `app/core/safety_guards.py`: Safety utility to scan for forbidden imports in the live scoring path.

### app/intelligence (1 files, 260 lines)

- `app/intelligence/market_manipulation.py`: VÉLØ Oracle - Market Manipulation Detection Detect suspicious betting patterns and market manipulation

### workers/spotlight_parser_v2.py (1 files, 241 lines)

- `workers/spotlight_parser_v2.py`: VÉLØ Spotlight Parser v2 ========================= Correctly parses F_0016_XX Spotlight PDFs.

### new_build_velo/passport_lookup.py (1 files, 239 lines)

- `new_build_velo/passport_lookup.py`: passport_lookup.py — Live Join Module for Horse Passports Provides fast in-memory lookup of passport features for a list of runners.

### new_build_velo/decision_policy_v1.py (1 files, 157 lines)

- `new_build_velo/decision_policy_v1.py`: New Build Decision Policy V1 A lane classifier that sits on top of Champion V1 predictions.

### new_build_velo/policy_v1.py (1 files, 112 lines)

- `new_build_velo/policy_v1.py`: Apply New Build Decision Policy V1 (Consolidated).

### src/constants.py (1 files, 80 lines)

- `src/constants.py`: VÉLØ Canonical Contract ======================== Single source of truth for all enum values used across the system.
