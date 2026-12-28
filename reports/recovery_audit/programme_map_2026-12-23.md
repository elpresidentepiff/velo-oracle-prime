# VELO programme map — what the repository holds, by area, with the data beside it (2026-12-23)

Generated from `file_ledger_2026-12-23.csv` (corrected run: 227 live) (class, lines, FOCUSED commits: a commit touching more than 20 files is a
bulk edit and does not count as work on a file) plus read-only counts from the database. It is a map, not a verdict:
each verdict below is labelled **READ** (I read the code or ran the query) or **INFERRED** (from class, docstring, history).
INFERRED verdicts must be confirmed by reading before anything is moved or deleted (playbook P3).

## 1. The code, by area (top 28 by lines)
| area | files | lines | LIVE | DOC_MANUAL | TEST_ONLY | UNPLUGGED | ARCHIVE/QUAR/DOCS/RES | TEST | focused commits 2026 | last focused edit |
|---|---|---|---|---|---|---|---|---|---|---|
| scripts/ops | 398 | 110023 | 119 | 24 | 63 | 192 | 0 | 0 | 701 | 2026-12-23 |
| archive/dead_scripts | 124 | 30894 | 1 | 0 | 0 | 0 | 123 | 0 | 4 | 2026-07-27 |
| scripts/audit | 65 | 24798 | 6 | 8 | 7 | 44 | 0 | 0 | 43 | 2026-12-14 |
| archive/legacy | 52 | 15351 | 0 | 0 | 0 | 0 | 52 | 0 | 0 | - |
| src/velo | 67 | 14655 | 41 | 10 | 10 | 6 | 0 | 0 | 146 | 2026-12-17 |
| workers/ingestion_spine | 39 | 7416 | 0 | 0 | 9 | 30 | 0 | 0 | 72 | 2026-05-29 |
| app/services | 25 | 6916 | 7 | 2 | 10 | 6 | 0 | 0 | 93 | 2026-12-14 |
| app/ml | 25 | 6554 | 0 | 5 | 14 | 6 | 0 | 0 | 3 | 2026-04-23 |
| scripts/backtest | 17 | 5273 | 0 | 1 | 1 | 15 | 0 | 0 | 7 | 2026-12-05 |
| src/intelligence | 17 | 5098 | 9 | 2 | 1 | 5 | 0 | 0 | 35 | 2026-12-05 |
| src/v13 | 23 | 4970 | 0 | 2 | 1 | 20 | 0 | 0 | 31 | 2026-03-18 |
| app/main.py | 1 | 4420 | 1 | 0 | 0 | 0 | 0 | 0 | 105 | 2026-12-05 |
| research/v13 | 11 | 4074 | 0 | 0 | 0 | 0 | 11 | 0 | 12 | 2026-12-05 |
| scripts/train | 24 | 3652 | 0 | 1 | 0 | 23 | 0 | 0 | 5 | 2026-12-05 |
| src/modules | 12 | 3213 | 1 | 1 | 0 | 10 | 0 | 0 | 1 | 2026-12-12 |
| src/features | 7 | 3148 | 1 | 0 | 1 | 5 | 0 | 0 | 2 | 2026-12-05 |
| app/engine | 14 | 2902 | 0 | 5 | 8 | 1 | 0 | 0 | 24 | 2026-04-23 |
| src/memory | 7 | 2892 | 0 | 0 | 5 | 2 | 0 | 0 | 6 | 2026-03-10 |
| src/training | 7 | 2395 | 0 | 0 | 1 | 6 | 0 | 0 | 0 | - |
| app/intelligence | 11 | 2362 | 1 | 3 | 5 | 2 | 0 | 0 | 5 | 2026-06-19 |
| docs/stabilization | 6 | 2315 | 0 | 0 | 0 | 0 | 6 | 0 | 6 | 2026-06-02 |
| workers/velo_vox | 9 | 2245 | 4 | 0 | 0 | 5 | 0 | 0 | 8 | 2026-12-05 |
| src/agents | 8 | 2127 | 0 | 0 | 0 | 8 | 0 | 0 | 2 | 2026-03-28 |
| quarantine/app | 5 | 2071 | 0 | 0 | 0 | 0 | 5 | 0 | 5 | 2026-05-27 |
| src/data | 6 | 2059 | 1 | 1 | 0 | 4 | 0 | 0 | 3 | 2026-04-23 |
| src/tracks | 2 | 1858 | 0 | 0 | 1 | 1 | 0 | 0 | 2 | 2026-02-17 |
| app/playbooks | 5 | 1734 | 1 | 3 | 0 | 1 | 0 | 0 | 11 | 2026-07-28 |
| src/monitoring | 6 | 1620 | 1 | 0 | 2 | 3 | 0 | 0 | 3 | 2026-05-29 |

How to read it: LIVE = reached from a Railway entry point. DOC_MANUAL = not live but named in an operator doc. TEST_ONLY = only tests
reference it. UNPLUGGED = nothing references it. **Only 18 of the 588 unplugged files have three or more focused commits this year;
353 have none.** "Recently edited" in earlier numbers was bulk-edit noise.

## 2. The data (exact counts, read-only, 2026-12-23)
| asset | rows | last write | state |
|---|---|---|---|
| `public.raceform` | 1,387,120 | race date 2025-07-05 | **frozen historical asset**; no live code writes it |
| `intelligence.*` (2024 and 2025: RPDC tags, plot flags, setup-restore, handicap trajectory, run history, identity) | about 1.2M (169,702 and 84,049 per family) | static | **frozen asset**; read by the agent tools and audits |
| `public.horse_profiles` / `historical_feature_store` / `horse_mark_profile` | 183,699 / 31,936 / 27,526 | April 2026 | frozen; training inputs |
| `formfav_market_snapshots`, `formfav_runner_form`, `formfav_races/results/predictions` | 349,665 / 126,319 / 12k each | **2026-12-23 19:05** | alive (FormFav live worker) |
| `canonical_model_scorecards`, `canonical_learning_events` | 195,480 / 6,057 | 12-23 01:38 / 12-22 21:25 | alive (EOD) |
| `sigma_audits`, `velo_learning_events`, `learned_patterns` | 171 / 286 / 36 | 12-23 01:45 | alive |
| `rich_context_challenger_scores`, `rich_context_shadow_packets`, `today_rpdc_tags` | 470 / 544 / 18,527 | 12-22 | alive (shadow lanes) |
| `race_attribution` | 2,352 | **2026-12-12** | stale: writer is an unplugged script (manual) |
| `world_*` (scorecards, sigma audits, learning events, pipeline runs) | 52,440 / 5,398 / 8,369 / 4,111 | **2026-12-07** | **idle 16 days**, nothing schedules it (E-28) |
| ~73 public tables | 0 | n/a | genuinely empty (an estimate said 197; exact counts say 73) |
| at least 40 tables of unrelated products | various | various | shared project (E-29) |

Every table written in the last two days is mentioned by live code, so there is no hidden laptop-only production for those.

## 3. Programme verdicts (v0)
| programme | what it is | evidence | verdict | next action |
|---|---|---|---|---|
| Core daily pipeline (RP capture -> FormFav readiness gate -> scoring -> sigma -> canonical scorecards and learning events) | the thing that earns its keep | READ (Railway configs, DB freshness, gate code in PR #261 work); 227 live files, 44% with no test mentioning them | **KEEP; test the 120 untested live files first** | P2 |
| Shadow lanes: MDS heavy, mid-price, rich-context challenger, RPDC daily, velo_prime_ensemble (684 lines, 15 focused commits) | disciplined shadow research that is actually wired in and writing daily | READ (DB writes through 12-22; live code mentions) | **KEEP; the "edge" machinery is live, not lost** | P4: re-measure each claim |
| Research scripts behind the claims (`place_frame_economics_audit`, `audit_vp30_lineage`, `midprice_leakage_audit`, `fit_rich_context_challenger_v1/v2`, `train_new_build_soft_label_challenger`, `train_sqpe_midprice_specialist`, `train_rpdc_specialist_model`, RPDC audits) | how the +73% / +11.86% / +13.5% numbers were produced | INFERRED (names, class UNPLUGGED, 0-2 focused commits) | **MANUAL-TOOL: keep, add to runbook, re-run read-only in P4** | P4 |
| World shadow (AU/CA/FR/HK/JP/US) | complete evidence + settlement system, PAPER only, 5,398 graded picks | READ (tables, results, docs) | **DECIDE: schedule on Railway, or archive.** No price edge shown; `learning_eligible` is false on every row | E-28 |
| Learning-loop v2 design (`src/velo/learning/*`, `docs/current/LEARNING_EVENT_V2.md`) | the corrected learning-event design, tested | INFERRED (TEST_ONLY, 5 files, 2,091 lines) | **READ before deciding**: it may be the intended replacement for the live builder, or a superseded draft | P3 |
| Report-only mission builders (RESULTS-01/02, COURSE-00/00A, J30-FOR, VFU-xx): 12 files / 12,098 lines say REPORT_ONLY in their docstring; the wider mission-tagged family is about 54 files / 34k lines | one-off forensic audits with tests | INFERRED (docstrings, class) | **ARCHIVE candidates** once their outputs are confirmed stored | P3, P8 |
| Racing-API-era ingestion (`workers/ingestion_spine`, `workers/ingestion_scheduler.py`: ~8k lines) | the first ingestion service | READ (deployed service config, history) | **ARCHIVE** after the service is retired | E-26/E-27 |
| Original 5-agent engine (`app/engine/orchestrator.py` + agents, `app/intelligence/chains`) | March 2026 architecture | INFERRED | **ARCHIVE candidate** (superseded by velo_prime_ensemble) | P3 |
| v13 doctrine/governance (`src/v13/*`, 20 files, last focused 03-18) | an earlier governance layer | INFERRED | **READ**: Playbook G is learning per CLAUDE.md, so find which code actually runs it | P3 |
| `archive/dead_scripts` | archived scripts. `app/main.py` NAMES two of them (`close_sigma_loops.py` in a deliberate 501 "archived/disabled" reply; `ingest_spotlight_pdf.py` in a not-found fallback) but launches neither | READ (checked the code; an earlier audit run wrongly counted these as launches) | **Safe to leave archived.** Keep the audit's "name-match-only" flag on them | P8 |
| Corrupt files (E-23) | NUL-padded or truncated, unreferenced | READ | **DELETE-CANDIDATE** | P8 |
| The data (raceform 1.39M rows, intelligence 1.2M, horse_profiles 184k) | the irreplaceable part | READ (exact counts) | **The real gold. Export a backup before any clean-up.** | operator |

## 4. What this map says in plain words
- The edge machinery you remember is not lost: it is live as shadow lanes and writes every day. What is unplugged is mostly the research scripts that produced the headline numbers; they are tools to re-run, not code to wire in.
- The one big idle system is World. It works, it is measured, it has no scheduler and no demonstrated edge.
- The largest asset is data, not code, and none of it has a live writer. Back it up first.
- The "live" list was overstated by 19 files on first count: a safety blocklist naming quarantined betting agents made the Betfair client, the playbook orchestrators, `app/vetp` and `execution_risk` look live. The audit now counts a bare file name only in launch-shaped strings; live is **227**, not 248 (two more files were live only through dangling imports into `quarantine/`).
