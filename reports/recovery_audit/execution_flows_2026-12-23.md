# Execution flows — what the code graph sees, and what it cannot (2026-12-23)

GitNexus models **514 execution flows** (an entry function followed through calls to a terminal function). This page classes each
flow by the file where it STARTS, using the corrected ledger (live = 227 files). Evidence is the graph plus the
ledger; where a file was only skimmed (docstring) it is marked *skimmed*.

## 1. Headline
| where the flow starts | flows | distinct entry files |
|---|---|---|
| LIVE code (production runs it) | 139 | 24 |
| TEST_ONLY code | 163 | 32 |
| UNPLUGGED code | 129 | 37 |
| ARCHIVE / quarantine / docs | 63 | 21 |
| DOC_REFERENCED_MANUAL | 20 | 10 |

- **Only 139 of 514 flows (27%) start in code production runs.** The rest describe code nothing runs.
- Depth: {3: 316, 4: 133, 5: 46, 6: 17, 7: 1, 8: 1} (steps: flows). Longest is 8 steps. 293 flows cross functional clusters, 221 stay inside one.
- **The graph's flows do not contain the daily pipeline.** The morning and evening runs advance by launching scripts as subprocesses; a call graph stops at each launch. The real chain is in section 6.

## 2. VITAL: flows that start in live code
Entry files with the most flows: `app/main.py` (48), `scripts/ops/run_execution_bridge_shadow.py` (9), `scripts/ops/run_formfav_uk_enhanced_shadow.py` (9), `scripts/ops/run_results_sigma.py` (8), `scripts/ops/stages/stage_prime_scoring_loop.py` (6), `new_build_velo/paper_scorer.py` (5), `scripts/ops/build_innovation_protocol.py` (5), `scripts/ops/new_build_horse_passports.py` (5).

| entry (live) | converges on | flows |
|---|---|---|
| `app/main.py` | `app/core/runtime_env.py` | 9 |
| `app/main.py` | `src/velo/race_identity.py` | 9 |
| `app/main.py` | `quarantine/app/services/model_manager.py` | 8 |
| `app/main.py` | `workers/racing_api_normalizer.py` | 5 |
| `app/main.py` | `app/world_dashboard.py` | 5 |
| `scripts/ops/run_formfav_uk_enhanced_shadow.py` | `src/velo/racecard_loader.py` | 5 |
| `scripts/ops/run_execution_bridge_shadow.py` | `src/velo/verdict_loader.py` | 4 |
| `app/main.py` | `src/intelligence/velo_prime_ensemble.py` | 4 |
| `app/main.py` | `app/main.py` | 4 |
| `scripts/ops/build_innovation_protocol.py` | `scripts/ops/build_innovation_protocol.py` | 4 |
| `scripts/ops/run_execution_bridge_shadow.py` | `src/velo/execution_bridge.py` | 4 |
| `scripts/ops/stages/stage_prime_scoring_loop.py` | `src/intelligence/nds.py` | 4 |
| `scripts/ops/new_build_horse_passports.py` | `new_build_velo/horse_passport.py` | 4 |
| `scripts/ops/run_multimodel_sigma.py` | `src/velo/verdict_loader.py` | 4 |

What the live flows converge on (hubs, all flows; the second number counts those that start live):

| terminal file | flows | from live | class |
|---|---|---|---|
| `quarantine/app/services/model_manager.py` | 24 | 8 | ARCHIVE_DOCS_RESEARCH |
| `app/core/runtime_env.py` | 16 | 13 | LIVE |
| `src/velo/racecard_loader.py` | 14 | 9 | LIVE |
| `workers/ingestion_spine/db.py` | 14 | 0 | UNPLUGGED |
| `workers/racing_api_normalizer.py` | 13 | 5 | LIVE |
| `src/memory/memory_engine.py` | 12 | 0 | TEST_ONLY |
| `src/velo/verdict_loader.py` | 11 | 11 | LIVE |
| `src/intelligence/velo_prime_ensemble.py` | 11 | 4 | LIVE |
| `src/velo/race_identity.py` | 11 | 9 | LIVE |
| `src/velo/race_metadata_resolver.py` | 10 | 3 | LIVE |
| `app/intelligence/narrative_disruption.py` | 8 | 0 | DOC_REFERENCED_MANUAL |
| `app/intelligence/chains/market_chain.py` | 8 | 0 | TEST_ONLY |

Reading: `app/main.py` (the web app) starts 48 flows and is by far the biggest origin. The shared plumbing every live path depends on is `runtime_env` (configuration and key names), `race_identity` (one canonical race identity), `verdict_loader` (the single reader of stored verdicts), `racecard_loader`. These are the files to protect with tests first.

## 3. DEFECTS the flow review exposed
- **Four imports in live code point at modules that do not exist** (audit section H). Two are dead product endpoints in the web app: `/api/v1/predict/quick` imports `app.services.model_manager` and `/api/v1/system/models` imports `app.ml.model_ops.loader`. Both modules were moved to `quarantine/` in the June hardening; the endpoints fail when called (caught, returns an error). The other two have fallbacks (`rich_context_challenger_features_v3` is a "not yet built" placeholder; the EOD study layer falls back to `scripts/audit/`). Nothing fails at import time.
- The graph linked those imports to the quarantine copies **by name**, which made `quarantine/.../model_manager.py` the single largest "live" hub (24 flows). A graph edge is not proof the import works.
- **`app/api/v1/*` is an entire unmounted API** (intel, predict, system, models, health: about 45 flows, 9% of all flows). `app/api/router.py` builds an `api_router` from it and nothing outside tests imports that. `app/main.py` defines its own `/api/v1/...` routes inline.

## 4. SHIT: big flow clusters in code nothing runs (candidates to archive; skimmed)
| flows | file | what it is | verdict |
|---|---|---|---|
| 32 | `app/api/v1/intel.py` (+ `app/intelligence/chains/*`) | intelligence-chain API endpoints | unmounted: ARCHIVE |
| 16 | `workers/velo_ops_worker.py` (1,057 lines) | "Ops Worker V2 deterministic daily orchestrator" | superseded by `run_full_raceday.py`: ARCHIVE |
| 16 + 14 | `workers/ingestion_spine/trpc_adapter.py`, `db.py` | the Racing-API-era ingestion service | ARCHIVE once the service is retired |
| 14 + 12 | `src/memory/integrate.py`, `memory_engine.py` | an older race memory engine and its CLI | needs a read before archiving |
| 8 | `app/api/v1/system.py` | unmounted diagnostics API | ARCHIVE |
| 7 + 6 + 6 + 6 | `vfu_*` investigations, `build_j30_forensic_pack.py` | one-off dry-run forensic missions | ARCHIVE after outputs are confirmed stored |

## 5. GOLD? unplugged files with real substance (skimmed; read before deciding)
| flows | file | docstring says | why it matters |
|---|---|---|---|
| 12 | `scripts/audit/audit_live_weight_contract.py` (529 lines) | proves the ensemble inputs actually passed by `score_race_velo_prime()` on a real race | the only check that the live formula matches its documented contract, and **nothing runs it** |
| 7 | `scripts/backtest/live_sidecar_ablation_audit.py` (523) | audits live-weighted sidecars against persisted verdicts and results | does each sidecar earn its weight? A P4 tool |
| 6 | `scripts/audit/build_industry_selection_league.py` (736) | league tables of stored Racing Post industry selections vs results | VELO against professional tipsters: the comparison an investor will ask for |
| 8 | `scripts/ops/run_agent_harness.py` (237) | "the single entry point" of an agent harness | unread |

## 6. The real daily chain (from the code, not the graph)
**Morning** (`velo-rp-capture`, 07:00 UTC): `rp_cloud_raceday.py` runs the FormFav readiness gate, captures the Racing Post index, builds the URL list, then hands over to `run_full_raceday.py`, whose steps run in this order:
0 FormFav readiness · 1 capture index · 2 URL list · 3 capture racecards (3.5 intl) · 4 parse · 5 validate injection · 5.1 backfill races · 5.5 racecard_merged · 5.55 arrival snapshots · 5.6 FormFav UK enhanced shadow · 6 New Build feed · 8.5 RPDC daily (b, c scorecards) · **9 live scoring `run_prime_today.py`** · 9.1 radical (no-RPR) shadow · 9.1b mid-price shadow · 9.1c MDS-heavy shadow · 9.1d horse-history shadow · 9.2 tri-lane stress · 9.3 agent review · 9.4 deep race agent · 9.5 course master · 9.6 old-VELO three-option card, then integrity check and persistence. About 45 stage scripts launched in one run.

**Evening** (`velo-results-sigma`, 21:00 UTC): `rp_cloud_eod.py` captures results, then `run_full_raceday_eod.py` launches 35 stages: results sigma, multi-model sigma, execution-bridge shadow (paper), place-stack shadow, canonical scorecards and learning events, the council, mission control, the watchdog and integrity check, and the persist steps.
