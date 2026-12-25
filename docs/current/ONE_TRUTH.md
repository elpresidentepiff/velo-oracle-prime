# ONE TRUTH — VÉLØ ORACLE PRIME

> **IF THIS FILE CONFLICTS WITH ANY OTHER DOC, THIS FILE WINS UNTIL OPERATOR SAYS OTHERWISE.**

**Effective:** 2026-11-02 (Railway cloud-EOD recovery contract; cloud RP capture cutover 2026-10-21) · **Branch:** `main` — THE only production branch · **Verified against code, Supabase morning truth, and Railway service state.**

**This file supersedes:** `THE_NEW_TRUTH.md`, `CURRENT_RUNTIME_TRUTH.md`, root `CLAUDE.md` state claims, all numbered docs in `docs/` flat directory.
**This file defers to:** root `THE_ONE_TRUTH.md` for step-by-step command detail (Steps 1–20), `docs/current/RACE_DAY_RUNBOOK.md` for the lifecycle.
**Agent wiki (added 2026-07-06, DOCS-01):** `docs/current/SYSTEM_MAP.md` (architecture), `docs/current/AGENTS.md` (roles), `docs/current/VFU_INDEX.md` (VFU-01 to VFU-21 index), `docs/current/CURRENT_STATE.md` (fast orientation), `docs/current/FORBIDDEN_ACTIONS.md` / `docs/current/LIVE_VS_DRY_RUN.md` (safety vocabulary), `docs/current/ARTIFACT_REGISTRY.md` (output index). This file remains the single source of truth for state; the wiki is navigation, not a second truth file.

**Operational inventory:** `docs/current/PLATFORM_CONTROL_REGISTER.md` records the currently verified GitHub, Railway, Supabase, branch and service state. It is an evidence register, not a competing doctrine file.

## THE VELO BIBLE — what is true today (verified 2026-12-23; where it conflicts with a dated section below, THIS wins)

**How to read the tags.** Every claim says how it was checked: `[code]` read in the code · `[db]` an exact query against the system of record · `[railway]` a service config or deployment read · `[graph]` the GitNexus code graph · `[ci]` a workflow file · `[measured]` computed from stored results · `[claimed]` stated in a comment or old doc and NOT re-checked. Counts from database *estimates* are never used here: estimates were wrong by up to 100x. Evidence files: `reports/recovery_audit/` (ledger, flows, manifest, programme map, P3 queue). Defects: `docs/current/DIARY.md` E-list. Security-relevant findings are deliberately not in this public file (E-26).

### 1. What VELO is, in one honest paragraph
VELO is a UK/Irish horse-racing selection system. Each morning it logs into Racing Post, captures the day's cards, checks that a second data source (FormFav) is stored first, scores every runner with an ensemble, freezes a verdict, and each evening settles it against results and records the outcome (sigma). It runs unattended on Railway from two cron jobs plus one always-on worker. Around the live scorer it runs about twenty shadow lanes that are scored and recorded but never staked. `[railway][code][db]` **It has not demonstrated a betting edge, and on the evidence so far it does not have one.** Its top pick wins 23-25% of races (the market favourite wins 34%) and loses about 19% of flat stakes at official starting price, or 7.8% at the price stored when the pick was frozen. `[measured]` What it does have is unusually rigorous evidence capture: every card, price, verdict and result is stored, and a completeness gate decides what may be learned from. `[db][code]`

### 2. What runs in production (read from Railway, 2026-12-23) `[railway]`
| Service | What it runs | When | Role |
|---|---|---|---|
| `velo-rp-capture` | `scripts/ops/rp_cloud_raceday.py` | cron 07:00 UTC | the morning chain (section 3). Last run 12-23 exited non-zero on a no-racing day; fixed in PR #261, unmerged |
| `velo-results-sigma` | `scripts/ops/rp_cloud_eod.py --execute --no-notify` | cron 21:00 UTC | the evening chain |
| `velo-formfav-live` | `scripts/ops/formfav_live_worker.py` | always on | FormFav ingestion for gb, ie, au, ca, fr, hk, jp, us |
| `velo-formfav-uk-shadow` | `scripts/ops/run_formfav_uk_enhanced_shadow.py --countries gb,ie` | cron 08:30 UTC | FormFav enrichment packet |
| `velo-oracle` | `gunicorn app.main:app` | always on | dashboard and API (reads Supabase) |
| `velo-prime-scoring` | the same script as `velo-rp-capture` | **no schedule** | a label that `pipeline_runs` still uses; unused otherwise |
| `velo-oracle-prime` | no start command set in Railway | none | unclear; see drift ledger |
| `velo-daily-ingestion`, `velo-shadow-lab` | legacy | none | every deployment REMOVED: configuration only |
| `ingestion-spine` | legacy ingestion service | still deployed (last deploy 2026-04-16) | decision pending (E-26) |
| `presidente-bot` | a different repo | n/a | outside this repo; needs its own review |
| `Postgres-8kOH` | a Railway database | n/a | no VELO service is verified to use it |
Every repo service deploys commit `c2818476` (PR #260, 2026-12-21). Merging a PR to `main` redeploys them.

### 3. The daily chain, in order `[code]` (the code graph cannot see this: stages are launched as subprocesses)
**Morning** `rp_cloud_raceday.py` runs the FormFav readiness gate (at least 1 race stored, form on 100% of races, runner stats on at least 80%, form updated within 7 h, worker heartbeat within 30 min), captures the Racing Post index, builds the URL list, then hands to `run_full_raceday.py`: 0 FormFav readiness · 1 capture index · 2 URL list · 3 capture racecards · 4 parse · 5 validate injection (fail closed) · 5.1 backfill races · 5.5 merged racecards · 5.55 arrival snapshots · 5.6 FormFav UK enhanced shadow · 6 New Build feed · 8.5 RPDC daily · **9 live scoring `run_prime_today.py`** · 9.1 no-RPR shadow · 9.1b mid-price shadow · 9.1c MDS-heavy shadow · 9.1d horse-history shadow · 9.2 tri-lane stress · 9.3 agent review · 9.4 deep race agent · 9.5 course master · 9.6 old-VELO three-option card · integrity check and persistence. About 45 stage scripts. A UK racing day is never scored before FormFav is stored; the bypass flag `--allow-partial-formfav` is forbidden (it sets the coverage floor to zero).
**Evening** `rp_cloud_eod.py` captures results, then `run_full_raceday_eod.py` launches 35 stages: results sigma, multi-model sigma, execution-bridge shadow (paper), place-stack shadow, canonical scorecards and learning events, the council, mission control, the truth watchdog, integrity check, persistence.
**No UK/IRE racing 23, 24, 25 Dec. Next card Sat 26 Dec (Boxing Day, 11 meetings).** Run `scripts/ops/racing_day_preflight.py --dates 2026-12-26` (PR #261) at about 12:00 and 18:00 UTC on 12-25 and 06:30 UTC on 12-26; start nothing until it prints READY.

### 4. How the live score is made `[code]`
`score_race_velo_prime()` in `app/services/velo_prime_service.py` calls the live model `sqpe_v17` and three shadow variants (no-RPR, v18 clean, v18 sp), then `VeloPrimeEnsemble` (`src/intelligence/velo_prime_ensemble.py`) combines the components as a weighted average **normalised by the active weights**, clamped to 0.001-0.999. Live profile `SQPE_IMPROVEMENT_MDS_V1` (default; the env var `VELO_ENSEMBLE_PROFILE` can switch it, and the Railway services read do not set it `[railway]`): `VP = (0.45 sqpe_v17 + 0.12 improvement_score + 0.10 market_deception_score) / 0.67`. `place_prob` is a badge only, `longshot_score` is frozen at zero, `release_window_score` and `comment_intel_score` are stored but weightless. The Playbook G doctrine multiplier is computed and logged but not applied (shadow mode). All model files are in git (`models/`, 47 MB) and must load under `scikit-learn==1.8.0` and `lightgbm==4.6.0`. **The code comment "ROI +13.5% (n=338, 2026-05-08)" for this profile is `[claimed]`: the live record since then does not reproduce it (section 6).**

### 5. What the system of record holds `[db]` (exact counts, 2026-12-23)
| Table | Rows | Span / state |
|---|---|---|
| `velo_verdicts` (one frozen verdict per race) | 8,506 | 2026-03-15 to 12-22, 209 days, 4 engine variants |
| `canonical_model_scorecards` (every model and lane, every runner) | 223,261 | 2026-05-27 to 12-22, 127 days, 24 model/lane variants |
| `canonical_learning_events` | 201,141 | same span; learning is gated per event |
| `sigma_audits` (settled top picks) | 6,889 | 2026-01-09 to 12-22; 4,202 graded, 3,980 priced |
| `pipeline_runs` | 610 | 2026-03-15 to 12-23 |
| FormFav (`formfav_*`) | factual captures 762,134; runner form 126,364; races 12,281; results 12,117; predictions 11,988; market snapshots about 350,000 (database estimate; the exact count times out) | current to 12-23 19:05 UTC |
| `racing_horse_runs`, `runner_release_candidates`, `today_rpdc_tags` | 148,539; 84,026; 18,527 | current to 12-22 |
| `raceform` (historical form) | 1,387,120 | **frozen: ends 2025-07-05**; no live code writes it |
| `intelligence.*` (RPDC tags, plot flags, trajectories, 2024-25) | about 1.2 million | **frozen**; no live code writes it |
| `world_*` (international shadow) | scorecards 52,440; sigma audits 5,398 | **idle since 2026-12-07**; nothing schedules it (E-28) |
| `race_attribution` | 2,352 | stale since 12-12 (manual script) |
Of 234 public tables, 161 hold data and 73 are empty; at least 40 tables belong to unrelated products sharing the project (E-29). Models and lanes in the scorecards: the live `MAIN_VELO_PRIME` (4,788 rows, 126 days) plus shadows `CHAMPION_INTENT_SHADOW`, `MIDPRICE_SPECIALIST_SHADOW`, `MDS_HEAVY_SHADOW_V1`, `NEW_BUILD_LANE_A/B/C_MODEL`, `OLD_VELO_WIN/PLACE/LONGSHOT_ROLE`, `SQPE_NO_RPR_SHADOW`, `SQPE_V18_CLEAN_SHADOW`, `SQPE_V18_SP_SHADOW` and others.

### 6. What it has actually achieved `[measured]` (queries: `reports/recovery_audit/p4_signal_ledger_queries_2026-12-23.sql`)
**Strike rate.** The live pick is the horse with the highest `velo_prime_prob` (the stored `top_rank_horse_id` equals it in 100% of 2,935 checked races). It wins **23-25%** of races: 25.0% over 3,060 races graded by sigma (Apr, Jul-Dec 2026) and 23.1% over 2,935 races on the results table (Sep-Dec). The two records agree on 99.7% of win/loss flags. Chance is about 10% (average field about 10 runners). **The market favourite wins 34.3% of the same races.**
**Return depends on which price you use, and the records of the same picks differ:**
| Basis (flat 1 unit on the top pick) | Races | Average price | ROI |
|---|---|---|---|
| price stored on the verdict when it was frozen (sigma `pick_sp`) | 3,060 | 6.25 | -7.8% |
| official starting price, canonical scorecards (`settled_sp_dec`, main lane, Sep-Dec) | 1,841 priced picks | 8.08 | **-18.5%** |
| official starting price, results table (`racing_horse_runs.sp_dec`, Sep-Dec) | 2,596 | 7.48 | **-19.1%** |
**Correction (2026-12-23): earlier text called the -7.8% figure "ROI at SP". It is not: it uses the pick-time price. Use about -19% as the starting-price figure.** Whether the pick-time price could actually be obtained is unverified (`captured_odds_dec` is empty on the main lane); only 638 of 2,957 main-lane picks since September are `official_evaluation_eligible`.
Monthly record at the pick-time price (sigma): Apr 128 races 23.4% / -25.4%; Jul 103, 24.3% / -38.2%; Aug 102, 28.4% / +14.7%; Sep 747, 23.8% / -7.1%; Oct 609, 27.8% / +5.7%; Nov 743, 24.5% / -13.3%; Dec 628, 24.4% / -10.2%. By tier: A 1,242 races, 31.6% / -1.9%; B 1,110, 21.3% / -17.2%; C 589, 19.5% / -6.9%; D 115, 18.3% / +14.0% (all at the pick-time price). May, June and Jan-Mar have no graded priced rows.

**Signal ledger: each signal's own top pick against what happened** (2,989 races Sep-Dec with a complete matched field and one winner; ROI at official SP; "winner rank" = where the actual winner sat under that signal, 0 = first, 0.5 = chance):
| Signal | Top pick wins | ROI at SP | Winner rank | Winner in its top 3 |
|---|---|---|---|---|
| **Market favourite (baseline)** | **34.3%** | -10.8% | **0.226** | 72.0% |
| `v18_sp` shadow (uses SP; 277 races only) | 30.2% | -9.9% | 0.273 | 65.7% |
| `market_deception_score` alone | 25.1% | -16.5% | 0.335 | 55.2% |
| `sqpe_v17` alone | 23.4% | -20.0% | 0.339 | 54.0% |
| **live blend `velo_prime_prob`** | **23.0%** | **-20.8%** | **0.349** | **53.4%** |
| `place_prob` | 20.8% | -26.1% | 0.368 | 52.1% |
| `improvement_score` alone | 15.3% | -26.3% | 0.394 | 46.5% |
| `sqpe_no_rpr_shadow` (2,628 races) | 14.5% | -27.0% | 0.372 | 50.6% |
| `v18_clean` shadow (277 races only) | 12.1% | -39.7% | 0.381 | 48.7% |
**Every lane, governed record** (`canonical_model_scorecards`, rank-1 pick per race, 2026-09-01 to 12-22, ROI at the settled starting price; lanes with at least 30 picks; Q6 in the queries file): `MARKET_BLIND_CORE_SHADOW_V1` 26.1% winners / -11.2% (510 picks, 12 days); `CALIBRATED_G_SHADOW_V1` 24.8% / -11.6%; `MDS_HEAVY_SHADOW_V1` 25.0% / -14.5% (2,467 picks); `SQPE_MDS_SHADOW_V1` 25.1% / -16.9%; **live `MAIN_VELO_PRIME` 23.4% / -18.5% (2,957)**; `NEW_BUILD_LANE_A/B/C` about 18% / -12% to -14% (they pick longer prices, average SP 12-13); `SQPE_NO_RPR_SHADOW` 21.1% / -25.5%; `CHAMPION_INTENT_SHADOW` 19.3% / -23.4%; `MIDPRICE_SPECIALIST_SHADOW` 16.4% / -28.9%; `OLD_VELO_WIN_ROLE` 23.2% / -18.3%, `PLACE_ROLE` 15.8% / -25.5%, `LONGSHOT_ROLE` 10.2% / -23.9%. **No lane is profitable.** The best are about as good as backing the favourite (-10.8%). **Model v18 (5 days, about 146 picks each):** `SQPE_V18_SP_SHADOW` 27.2% / -15.5% at an average price of 3.69 (it follows the favourite); `SQPE_V18_CLEAN_SHADOW` 15.9% / -37.1% (it is a real but weak model: honest holdout AUC 0.68 against chance). Model metadata `[code]`: `sqpe_v17` claims AUC 0.9296 and `sqpe_v18` (April) 0.9372, implausible for horse racing and consistent with leakage; `sqpe_v18_clean` (15 features, holdout from 2024-01-01, 25,883 races) AUC 0.6822; `sqpe_v18_sp` (20 features, includes the market) AUC 0.7981.

**What this says.** (1) Every signal beats chance (about 10%) and every one loses to simply backing the favourite, at picking winners and at return. (2) The live blend is slightly worse than two of its own ingredients: `market_deception_score` alone (25.1%) and `sqpe_v17` alone (23.4%). (3) `improvement_score` is the weakest ingredient (15.3%) yet carries 12 of the 67 weight points (18%) of the live formula. (4) The models built without RPR or the market (`no_rpr`, `v18_clean`) hit 12-15%, close to chance: the live model's skill comes from inputs that already encode the market and class. (5) **The code comment "ensemble surgery: ROI +13.5% (n=338, 2026-05-08)" is NOT reproduced**: on September to December the blend returns -20.8% against -20.0% for `sqpe_v17` alone and -16.5% for `market_deception_score` alone. `[claimed]` becomes `[refuted for Sep-Dec]`.
**Limits.** Gaps of 1-2 points between VELO signals are within noise (about 0.8 points standard error at this sample size); the 11-point gap to the favourite is not. The shadows `v18_*` have only 277 races (since 12-18). Ties at rank 1 count as picks. Place and each-way returns, price bands and tiers at official SP are not yet measured, so VELO may still add value in a segment this table does not test. **Still `[claimed]`, not yet re-checked:** sqpe_v17.1 AUC 0.9296 on a 2025 holdout (it uses RPR for about half its feature importance, grandfathered `[code]`); shadow Model C top-decile +11.86%; MDS+VP30 place ROI +73%; soft-label challenger AUC 0.7028. The international World shadow (11-05 to 12-07) shows the same pattern at the pick-time price: AU 28.2% winners at -7.3%, US 18.9% at 0.0%.

**Over time: was there a moment it went bad? No.** The live pick's win rate against the favourite's on the same graded races (Q7): Mar 18.9% vs 32.4% (37 races); Apr 23.4 vs 38.3 (128); **May: no graded rows**; Jun 25.5 vs 33.3 (514); Jul 25.8 vs 38.0 (694); Aug 28.4 vs 41.2 (102); Sep 23.8 vs 34.5 (747); Oct 27.8 vs 36.9 (609); Nov 24.5 vs 38.6 (743); Dec 24.4 vs 36.7 (628). The pick sat 8-15 points below the favourite in every month with data and has been flat at 24-28% since June; the swings in ROI (Aug +14.7%, Jul -38.2%, Nov -13.3%) at the pick-time price are luck on a 100-750 race month, not a decline. **"Feeding it more information" did not change the decision:** stored fields per runner grew from 35 (Mar) to 59 (Apr), 97 (May), 115 (Jun), 129 (Jul) and 136 (Dec), but the score still uses about 3 components (Q8), so the extra fields are logged for shadow lanes and research, not scored. The one month where something might have changed, May (ensemble surgery 05-08, Racing API retired 05-14, the hardening merge), has **no graded rows**, so any before/after effect of those changes cannot be measured from the record; the only comparison available is Mar-Apr (22% winners, 165 races) against Jun-Dec (about 25%), which is a small improvement, not a decline.

**Placings, accumulators and the three Old VELO roles together** (Sep-Dec, queries Q9-Q11). *Top-3 rate of one pick:* live `MAIN_VELO_PRIME` 54.4%, Old VELO WIN role 54.7%, PLACE role 45.5% (it picks longer prices: average SP 11.9), LONGSHOT role 36.6%; best lanes `MARKET_BLIND_CORE` 58.4%, `MDS_HEAVY` 56.7%. The favourite places 66-70%. *The three roles together* (2,557 races, always three different horses): at least one in the top 3 in **85.2%** of races, at least one winner in 48.5%, 1.4 placed horses per race; **backing all three to win returns -23.2%.** *The market's three shortest-priced horses in the same races:* top 3 in 94.8%, a winner in 69.8%, 1.72 placed horses per race, **-13.8%.** So the union covers a lot, but less than simply taking the three favourites, and it costs three stakes. *Accumulators:* a high per-race frame rate compounds fast the wrong way (a 55% leg over six legs lands about 3%), so a 75% day is a coverage figure, not an accumulator hit rate. *Place-only economics* (fields of 8+, official SP, ASSUMED 3 places at 1/4 or 1/5 odds because real each-way terms are not stored): the live pick when `velo_prime_prob` is 0.30 or more (1,213 races) places 55.6% and returns **-1.0% (1/4 odds) to -9.9% (1/5)**, against the favourite's -5.8% to -11.9% (1,985 races). That is the best area found and it is relatively better than the favourite, but it is break-even at best (standard error about 3.4 points), **not the +73% place ROI in the older notes (`[claimed]`, not reproduced)**. Next test: capture real place prices and terms, then measure place-only bets by segment.

**Accumulators and "where will we win"** (Sep-Dec; queries Q12-Q13). *The arithmetic first:* in an accumulator every leg multiplies, so the return per pound is the product of the legs' returns. Legs at -10% leave 0.9^n: a 4-fold keeps 66p in the pound, a 6-fold 53p, an 8-fold 43p; legs at -5% leave 81p, 74p and 66p. Accumulators magnify an edge and they magnify a loss; **the gold is legs with a positive return, not a high hit rate.** *Walk-forward scan:* every segment VELO records (tier, confidence, archetype, product, race type, confidence band, field size, pick price, whether the pick is the favourite) was tested on Sep-Oct and again on Nov-Dec against the favourite in the same races; about 46 segments qualified and **none is positive in both halves**. The best, chase races, was +9.4% then -1.8%. The high-hit-rate segments are `confidence = high` (419 races: 44% winners, 84% in the top 3, ROI about -2%), product `WIN_ONLY` (47% winners, 85% in the top 3, ROI -2.8% / -5.5%) and "pick is the favourite"; they are the favourite in a different jacket. *Agreement with the market:* when VELO's pick is the favourite (957 races) the favourite wins **42.5% in both halves**, places 79.2%, average SP 2.49, ROI -5.2%; when VELO picks something else (1,887 races) the favourite wins 30.6%, places 64.7%, SP 3.20, ROI -11.8%. The lift is stable, but those favourites are also shorter-priced, so most of it is the market's own price information. *What a 4-8 fold of such legs does:* win legs at 42.5% land 3.3% (4-fold) and 0.6% (6-fold) of the time; top-3 legs at 79% land 39% (4-fold), 24% (6-fold), 15% (8-fold); at -5% per leg the expected return is -19% (4-fold) to -34% (8-fold). **Where gold could still be:** price, not selection. The pick-time price gave -7.8% against -19% at SP on the same picks (**withdrawn as evidence: winners shortening is conditioned on the outcome and proves nothing; see the paired test below**), so a genuinely obtainable early or best price, or exchange price, is the one lever that can turn legs positive. Measure it with `captured_odds_dec` (live since 2026-12-13, needs about two weeks of data, then closing-line value by segment) and with real place prices and terms.

**Surface study (exploratory, Q14; surface derived from the going text, jump races not separated).** VELO is not over-weighted to all-weather by count (AW is 31.4% of 2,894 scored races, Sep-Dec; whether that matches the full UK/IRE card is unchecked), but **it is far worse there**: AW picks win 20.9% against the favourite's 35.5% and return **-35.9%** against -10.9%; turf and jumps win 25.2% against 35.7% and return -14.8% against -9.3%. All-weather costs about 21 points of ROI per pick. The older note "AW ROI chronically -20% to -46%" is consistent. VELO needs separate treatment (and separately fitted models) for all-weather, turf flat and jumps; a clean split by code is the first step of that study.
**Paired price movement (exploratory, Q15-Q16, not yet CLV).** Across ALL 2,596 picks (not just winners) the price stored on the verdict was at or above the official SP for 58.1%, median +4.2%. In each price band the picks' stored price sat 0% to +8% above SP (median) while other runners' stored prices sat 5% to 28% below SP. **Unverified, so do not call it CLV:** (1) are the picks' and other runners' prices from the same source and captured at the same time (`sp_dec_source`, `sp_dec_captured_at`)? (2) does any model input use information later than the captured price (the market-deception score is market-derived)? (3) was that price obtainable and matchable in size? The agreed plan: instrument every pick (price, source, timestamp, market, matchable or not) plus a defined closing price and the favourite as benchmark; report paired CLV and ROI with uncertainty and margin or commission; validate on prospective data only; **simulate folds only after a single-leg strategy has credible positive evidence.**

**Price-source and timing checks (2026-12-23, Q17): FAILED for the stored price, so the +4.2% / 58.1% figures above are withdrawn as evidence.** (1) No Sep-Dec verdict runner has `sp_dec_source` or `sp_dec_captured_at`; a missing price can be stored as 10.0 (2.5% of pre-off picks show exactly 10). `captured_odds_dec` is empty on all 42,650 December `canonical_model_scorecards` rows, so the "live since 2026-12-13" statement above is not true of this table. (2) 153 of 3,285 latest verdicts were written after the off (122 in December); input timing was not otherwise verified. (3) Obtainability cannot be tested: no stake size or matched volume is stored. (4) Independent same-source test, Nov-Dec, FormFav `best_win`, first quote after the verdict against last quote before the off (median 1 minute before): **1,145 picks, mean log movement -3.8% (by half-month -3.8, -3.4, -4.1; SE 0.8-1.4), 33.8% beat the close, 48.3% lengthened.** Other runners averaged about -10%, but that is not like for like (not matched by price band). Caveats: `best_win` is the best of however many quotes exist, so more quotes near the off lift the close; only about 1,145 of 1,500 verdict races matched. **No price edge is demonstrated. The surface split stays on hold.**

**Backfill at T-30 (2026-12-23, `scripts/audit/backfill_pick_prices.py`):** 1,361 picks from 4 Nov, FormFav `best_win` 30 minutes before the off against the last quote: mean log movement -4.3% (SE 0.4), 29.4% shortened, 50.3% lengthened; ROI -27.7% at T-30 and -29.4% at SP. 127 picks had no quote and 148 no race or result. Reconstructed prices, so not written to `captured_odds_dec`; the per-pick file is in the private backup.

### 7. The Laws and what actually enforces them `[code][ci]`
| Law (numbers as in the Law section below) | Enforced by | Verdict |
|---|---|---|
| 8 No live staking | CI runs `test_no_live_order_path.py` and `test_execution_risk.py` on every PR; a shallow AST scan (`app/core/safety_guards.py`) of three live files | **Enforced in CI, not at runtime** |
| 2 Racing API not live | CI blocks the source via `enforce_source_truth` and bans direct client imports | **Partly.** `api.theracingapi.com` is still named in 5 live files and raw credential reads remain; the ban only catches the client class |
| 1 Live weights frozen | the weights are constants in code; default profile | **Procedural, but proven once.** `audit_live_weight_contract.py` was repaired and run on 2026-12-22 (22 races): the live components are exactly `sqpe_v17` + `improvement_score` + `market_deception_score`. Across 5,578 live races Jun-Dec the first is always active, `improvement_score` in 95-100% and `market_deception_score` in 96-100%, `place_prob` and `longshot_score` in 0% `[db]`. Nothing runs the audit on a schedule (E-31) |
| 7 Learning blocked on degraded days | per-event gates in the learning builders; E-19 shows one gate was loosened for 12 days | **Enforced, but one gate was loosened for the events built 12-17 for 12-03..12-16; repair is PR #262** |
| 6 Supabase is the system of record | verdicts, scorecards and results are all there (section 5) | **Confirmed** `[db]` |
| 4 RPDC memory is never overwritten; 5 Mission Control never defaults | stated in the Law below | `[claimed]` this session: not re-verified |
CI itself: the main test job runs the tests of the legacy `workers/ingestion_spine/`; five targeted release checks run beside it. The full suite (257 files, 2,947 tests) is not in CI and is red on pristine `main` (67 failing, 1 collection error, E-22). 44% of live files (101 of 227) are not mentioned by any test. `[ci][measured]`

### 8. The code, by status `[code][graph]` (full ledger: `reports/recovery_audit/file_ledger_2026-12-23.csv`)
1,577 tracked Python files. **LIVE 227 (76,750 lines)**, reachable from the production entry points; 104 of them are reachable only through subprocess launches the code graph cannot follow. TEST 261. DOC-REFERENCED MANUAL TOOLS 95. TEST-ONLY 200. ARCHIVE/QUARANTINE/DOCS 206. **UNPLUGGED 588 (111,724 lines)**: nothing launches, imports or names them. Of those 588 only 18 have three or more focused commits this year (bulk edits are not work). Of 514 execution flows in the code graph only 139 start in live code. Four imports in live code point at modules that no longer exist (two dead web endpoints, E-30). The shadow lanes are live; what is unplugged is mostly the research scripts that produced the headline numbers.

### 9. What it depends on, to move it `[code]` (generated: `reports/recovery_audit/live_manifest_2026-12-23.md`)
Python 3.11-3.12 with the pins in `requirements_production.txt`; 79 environment variable names read by live code (names only in the manifest; values live in Railway); 56 database tables touched by live code; the 24 model folders in `models/` (all in git); outside services: Racing Post (logged-in HTML capture), FormFav API, Supabase, Telegram, OpenRouter/DeepSeek (LLM briefs only) and the decommissioned Racing API (still named, see section 7). Schedules: capture 07:00 UTC, FormFav UK shadow 08:30 UTC, evening 21:00 UTC; the FormFav worker is always on. Build files: `Dockerfile.rpcapture`, `Dockerfile.formfav`, `railway.toml`, `railway.eod.toml`, `railway.scoring.toml`.

### 10. Drift ledger: what this file used to say versus what is true (2026-12-23)
| Older claim (section) | Status | Evidence |
|---|---|---|
| `velo-prime-scoring` has cron `0 7 * * *` (System Map) | **DRIFTED**: no schedule now | `[railway]` |
| `ingestion-spine` branch deleted, "LEGACY, cannot be rebuilt" | **DRIFTED**: a deployment from April is still live | `[railway]` |
| `velo-oracle-prime` "no start command, no variables, IDLE" | **DRIFTED**: has variables and a 12-21 deploy; start command still unset | `[railway]` |
| Six services hold Racing API credentials | **DRIFTED**: more than six | `[railway]` |
| `velo-formfav-us-shadow` DEAD, `hermes-agent` retired | **CONFIRMED**: neither service exists now | `[railway]` |
| Live formula and weights (What is LIVE) | **CONFIRMED** | `[code]` |
| Live model files present | **CONFIRMED** | manifest `[code]` |
| Scoring cron on `velo-rp-capture` 07:00 | **CONFIRMED**; 12-23 run exited non-zero (no-racing day) | `[railway]` |
| System of record is Supabase `velo_verdicts` | **CONFIRMED** (8,506 rows); the evaluation record is the canonical scorecards and `sigma_audits` | `[db]` |
| FormFav / World "SHADOW ONLY, live" | **DRIFTED**: FormFav live; World scoring idle since 12-07 | `[db]` |
| "Live-path import of Racing API is a BLOCKER" (Law 2) | **VIOLATED**: five live files name the host | `[code]` |
| Subsystem Truth Board (2026-07-29), LLM council, Mission Control, Learning Loop Audit (2026-07-28) | **STALE** (5 months): not re-verified | n/a |
| "What is BLOCKED / KNOWN ISSUES (2026-07-28)" | **STALE**: the live defect register is the DIARY E-list | n/a |

### 11. What to do with the rest of this file
Sections below are dated history. **KEEP** (still the best reference): Law, What is VÉLØ, What is LIVE, Canonical Model Truth Spine, Standard Daily Operation, The One Command, What must happen BEFORE / AFTER, What blocks learning, Never touch without operator approval. **PARTLY SUPERSEDED**: System Map and Railway (service tables replaced by section 2; the build and deploy fault rules there still hold). **STALE**: Subsystem Truth Board, Learning Loop Audit, Deep Audit 2026-08-01, Known Issues. History is not deleted. Next steps are in the DIARY resume point.

### 12. The decision on the table: separate what works, rebuild only the model layer `[measured][code]`
**What works and should be kept as the platform:** the capture, gate, validate, persist and settle chain (sections 2-3), the evidence spine (verdicts, canonical scorecards, learning events, sigma), and the gating that decides what may be learned from. It is what exposed the model's real record. 227 live files, 76,750 lines; all model files in git; a generated move manifest.
**What does not earn its place:** the predictive layer. The live blend loses to the favourite, its headline AUC is not credible, `improvement_score` carries 18% of the weight and is the weakest ingredient, and none of about twenty lanes is profitable at starting price.
**Recommendation (evidence above; an operator decision):** do not rebuild the platform. (1) Tag `main` as the legacy baseline. (2) Extract a clean core from the move manifest and archive the 588 unplugged files and the quarantine into `archive/`, never deleting. (3) Build one clean, market-aware model in a new shadow lane on the honest foundation (`sqpe_v18_clean`: 1.45M training rows, holdout from 2024, no RPR, no post-race fields), judged by the SAME queries in `p4_signal_ledger_queries_2026-12-23.sql`. (4) **Promotion gate: beat the favourite's ROI at the settled starting price over at least 1,500 races with a stated interval; until then report "no edge".** (5) Keep reporting every lane against the favourite baseline.
**Do not claim to investors:** an AUC of 0.93, the +13.5% ensemble surgery, or ROI "at SP" of -7.8%. Do claim: rigorous, reproducible evidence capture and a measurement system that tests its own models honestly.

**Does a form model add anything to the market price? (2026-12-24, `scripts/audit/market_add_test/`, rules written before the result) `[measured]`: NO.** 54 form features from `raceform` (prior runs only), conditional logit fit 2021-22, combined with the market on 2023, tested on 18,720 GB/IRE races 2024-01 to 2025-07. Against Betfair SP the form weight was -0.001 and log-likelihood per race did not change (95% CI -0.00001 to 0.00000); value bets at BSP, 5% commission: 56 bets, -10.2% (CI -33% to +19%). Same with industry SP. Form alone picked 28.4% winners against the favourite's 34.2%. Exploratory: form also added nothing to Betfair's morning average price. Limits: one linear feature set; no sectional, GPS or video data.

**Each-way test, 2026-12-25: FAIL.** No form model; standard place terms at industry SP, GB+IRE. Every runner with positive expected value on unseen 2024 to 2025-07-05: 1,740 bets, ROI -7.9% (95% CI -21.7% to +9.8%); the same rule on 2021-23, where it was fitted, lost 17.4%. Higher thresholds turn positive only on the test years, on long odds with very wide ranges. Extra-place offers and best-odds terms were not tested. Code: `scripts/audit/each_way_test/`.

**Non-linear market-add test, 2026-12-25: FAIL.** LightGBM in place of the linear form model, same splits and pass mark. Against Betfair SP the log-likelihood gain was 0.00015 per race (95% CI 0.00002 to 0.00027), detectable but tiny; the primary bets (n=61) returned -24.5% (CI -49% to -0.8%). Against industry SP there was no gain. The test years had already been looked at. Code: `scripts/audit/nonlinear_test/`.

## Law (operator-decided, permanent unless stated otherwise)
1. VÉLØ is a behavioural prediction engine for racing. Live weights are **frozen**.
2. **Racing API is not live.** It may exist only as archived legacy, deleted dependency, sidecar reference, documented history, or non-live experimental adapter. Any live-path import of Racing API is a BLOCKER. No document may claim Racing API is connected.
3. The RP (Racing Post HTML) path is the live source path.
4. **RPDC is horse-career memory and deployment context. PDF intelligence is a separate feature and must never overwrite RPDC fields.** (Hijack `fda78d4` fixed 2026-06-10; PDF plot data lives in `full_analysis.plot_intel`.)
5. Mission Control derives source truth from the observability packet — never by default, never by inference. Missing/malformed packet = `UNKNOWN` = learning blocked.
6. Supabase is connected and is the system of record — verify it with `prove_supabase_persistence.py`, never assume it.
7. Learning is blocked on degraded days. No exceptions without operator approval.
8. No live staking. Not a tips service. Execution bridge is SIM/PAPER only with hard runtime guards.


## SYSTEM MAP — how VÉLØ actually runs (verified 2026-10-18 from Supabase + Railway, not from docs)

**Where the data really comes from.** Every row in `races` for 2026-10-01..10-18 has
`raw._velo_source = racing_post_account_racecard_capture` (11 race days, 0 rows from any other
source). The decommissioned Racing API fed nothing. Every `pipeline_runs` scoring row in that window has
`trigger_source = manual`, and the commit SHAs stamped on them (`82f2982`, `ac0d284`, `1673bc8`)
do not exist in the GitHub repo — scoring runs from a checkout that is **ahead of `main`**.
Friday 2026-10-16 has **no races and no verdicts**: nothing captured, nothing scored.

**The three lanes (this is the whole system):**

| Lane | Runs where | What | Status |
|---|---|---|---|
| 1. Capture + score | Railway `velo-rp-capture` (07:00 UTC) with local Windows fallback | RP HTML capture (logged-in Playwright in `Dockerfile.rpcapture`) → `rp_cloud_raceday.py` → canonical runner → Supabase; local `run_full_raceday.py` remains an operator fallback | LIVE. Cloud login and index capture were verified 2026-10-20. |
| 1B. Results + EOD | Railway `velo-results-sigma` (21:00 UTC) after its service config is verified as `/railway.eod.toml`; local Windows fallback remains supported | `rp_cloud_eod.py` reconstructs the exact scored universe from durable Supabase morning RP truth → authenticated RP HTML result capture → existing full EOD/Sigma/Council/Mission Control/learning chain | RECOVERY PREPARED 2026-11-02. Do not call it live until Railway shows the current `main` SHA/config and a dated `pipeline_runs` PASS/completed row. |
| 2. FormFav (world data) | Railway | `velo-formfav-live` 24/7 worker (ingest + hourly global EOD → `formfav_sigma_audits`); `velo-formfav-uk-shadow` cron `30 8 * * *` (enrichment packet) | LIVE, SHADOW ONLY. Prime does not read it. |
| 3. Dashboard | Railway `velo-oracle` (`app.main:app`, auto-deploys on push to `main`) | Reads Supabase only | LIVE |
| Storage | Supabase `ltbsxbvfsxtnharjvqcm` | System of record | LIVE |

**Every Railway service, one verdict each** (config read from Railway 2026-10-18):

| Service | Config | Verdict |
|---|---|---|
| `velo-oracle` | gunicorn `app.main:app`, `main` | KEEP — the dashboard |
| `velo-formfav-live` | `formfav_live_worker.py`, always on | KEEP |
| `velo-formfav-uk-shadow` | cron `30 8 * * *`, gb+ie | KEEP |
| `velo-formfav-us-shadow` | one-shot, **`--date 2026-10-11` hard-coded**, no cron | DEAD — runs nothing useful today |
| `velo-rp-capture` | cron/container → `rp_cloud_raceday.py` (`Dockerfile.rpcapture`) | KEEP — governed Racing Post HTML capture; login/index capture PASS on 2026-10-20 |
| `velo-prime-scoring` | **cron `0 7 * * *`, start command `rp_cloud_raceday.py`** (Railway config read 2026-11-15; the cron was added 2026-11-07) | LEGACY DUPLICATE — not the daily scheduler. It ran the same chain as `velo-rp-capture` at the same minute until `MORNING-TIMEOUT-OWNER-01`, after which its scheduled run stands down in code and only an authorised rescore runs here. Removing the cron or retiring the service needs operator approval |
| `velo-results-sigma` | required config `/railway.eod.toml`; cron `0 21 * * *` → `scripts/ops/rp_cloud_eod.py --execute --no-notify` | RECOVERY TARGET. The 2026-11-02 audit found it pinned to an Apr-26 deployment and the wrong non-ops script. Activation requires a current deployment plus the durable postconditions above. |
| `velo-daily-ingestion` | `workers/daily_pipeline.py`, Racing API creds, no schedule | LEGACY |
| `ingestion-spine` | branch `feature/v10-launch` (deleted), Racing API creds, build step rewrites source | LEGACY — cannot be rebuilt reproducibly |
| `velo-shadow-lab` | branch `shadow-lab` (deleted), no deployment | DEAD |
| `velo-oracle-prime` | no start command, no variables | IDLE |
| `presidente-bot` | **different repo** (`presidente-bot`, `master`); holds archived legacy provider, Supabase, Railway and trigger secrets | OUTSIDE this repo — unmapped |
| `Postgres-8kOH` | Railway Postgres | UNKNOWN — nothing in this repo is verified to use it |
| `hermes-agent` | — | RETIRED (operator) |

**Known contradictions to resolve (none resolved by this section):**
1. Six services still hold credentials for the decommissioned Racing API (`velo-prime-scoring`, `velo-results-sigma`,
   `velo-daily-ingestion`, `ingestion-spine`, `velo-oracle`, `presidente-bot`) although Law 2 says it is not live.
2. The text of "Railway — What It Actually Does" below (Sept 13) predates the FormFav services and
   says Railway runs one thing; it runs three lanes' worth. This map wins.
3. The laptop checkout is ahead of `main`. Until it is pushed, GitHub is not the system.
4. **Resolved 2026-10-20:** Railway RP login and HTML index capture succeed with the configured
   `RP_EMAIL`/`RP_PASSWORD`; the scheduled worker was failing before capture because its production
   image omitted `beautifulsoup4` and its config still pointed at the decommissioned Racing API runner.
   `velo-rp-capture` now runs the governed RP path. The duplicate `velo-prime-scoring` service
   remains unscheduled and still needs an owner-level Railway config update or retirement.

---

## What is VÉLØ?
An auditable UK/IRE horse-racing prediction system. It captures Racing Post HTML, scores every race with a governed ML ensemble, persists verdicts to Supabase, reconciles against results nightly (Sigma), and accumulates evidence under hard learning gates. **No live staking. Not a tips service.**

## What is LIVE
| Thing | Truth |
|---|---|
| Scoring entrypoint | Railway `scripts/ops/rp_cloud_raceday.py` (FormFav readiness → authenticated RP HTML capture → URL list → canonical `run_full_raceday.py --skip-capture`); local `run_full_raceday.py` is the operator fallback. `run_prime_today.py` remains the governed scoring sub-step. |
| Live formula | Profile `SQPE_IMPROVEMENT_MDS_V1`: `VP = (0.45·sqpe_v17 + 0.12·improvement_score + 0.10·market_deception_score) / 0.67` (`src/intelligence/velo_prime_ensemble.py:175-235`) |
| Live model files | `models/sqpe_v17/sqpe_v17.pkl` (retrained as v17.1 on 1.54M rows, 2025 holdout AUC=0.9296, promoted 2026-06-19), `models/specialist/improvement_model/`, `models/specialist/market_deception_model/` |
| RPR in the live model | `sqpe_v17.pkl` genuinely uses RPR (`rpr_num`+`rpr_vs_field` ≈ 50% of its real feature importance) — grandfathered by deliberate 2026-06-19 design, not a leak. See `docs/engineering/SOURCE_INCLUSION_POLICY_V1.md` for the full rationale and the empirical mid-price/short-fav band split that justifies it. New Build, Champion Intent Shadow, and No-RPR Shadow genuinely exclude it. |
| Stored but NOT weighted | `place_prob` (badge), `longshot_score` (frozen), `release_window_score`, `comment_intel_score` (stored-only) |
| Data source | Racing Post HTML via logged-in Playwright capture (`racing_post_account_collector.py`). UK/IRE only. |
| System of record | Supabase `velo_verdicts`; local backup `data/velo_prime_verdicts_YYYY_MM_DD.json` |
| Rollback | `VELO_ENSEMBLE_PROFILE=LEGACY_FULL_ENSEMBLE` |
| SP inference | Fixed 2026-06-18 (`b672f0e`): `_resolve_decimal_odds()` reads `best_odds_decimal` correctly; `sp_rank` and `is_fav` pre-injected across full field |

## What is SHADOW (no scoring effect)
New Build / Passport two-lane scorer · No-RPR model (parallel shadow — no RPR feature; promoted 2026-06-19 alongside sqpe_v17.1) · Playbook G sentient loopback (`sentient_state_shadow.json`) · Execution bridge paper ledger (SIM-only, hard LIVE guard) · Router lanes V1/V2/V6 · Shadow Model C · Race Shape v1 · BHA OR-diff and surface-trajectory badges (evidence only) · BHA form momentum sidecar (paper_scorer.py, 11,817 horses, slope/flag) · Claiming race OWNERSHIP_CHANGE badge (inline run_prime_today.py) · RPDC RS≥1.5 advisory gate (SR=44.7%, n=38).

## Paper Intelligence (dashboard/research overlays only — added 2026-06-21)
These do **not** alter live scoring, tiers, model weights, Supabase verdicts, router execution, Telegram, or staking.

| Layer | Entrypoint | Truth |
|---|---|---|
| Radical Shadow VELO | `scripts/ops/run_radical_shadow_today.py` | No-RPR/radical challenge lane; paper only |
| Tri-Lane V2 | `scripts/ops/run_tri_lane_stress_test.py` | Old/New/Shadow comparison; stress test only |
| Tri-Lane Agent Review | `scripts/ops/build_tri_lane_agent_review.py` | Race review instructions; paper only |
| Deep Race Agent V1 | `scripts/ops/build_deep_race_agent_v1.py` | Analyst gate and why-wrong notes; paper only |
| Course Master | `scripts/ops/build_course_master.py` | Course-level support/warning context; context only |
| Old VELO Three-Option Card | `scripts/ops/build_old_velo_three_option_card.py` | WIN / PLACE / LONGSHOT role card; operator only |

Daily order: run root `THE_ONE_TRUTH.md` Steps 1-9 first, then Steps 9.1-9.6, then dashboard review. Evening learning remains Steps 10-20.

## Multi-Model Tracking (added 2026-06-19)
Three models tracked independently via `run_multimodel_sigma.py` after sigma:

| Model | Entrypoint | Notes |
|---|---|---|
| Old VELO (live) | `run_prime_today.py` → `velo_prime_verdicts_YYYY_MM_DD.json` | Live scoring model — `SQPE_IMPROVEMENT_MDS_V1` |
| No-RPR shadow | `run_radical_shadow_today.py` | Radical challenge lane — no RPR feature |
| New Build | `new_build_two_lane_score.py` | Passport V1 champion — shadow only |

Ledger: `data/model_comparison_ledger.csv` (append-only). Run: `python scripts/ops/run_multimodel_sigma.py --date YYYY-MM-DD --execute`

**Ledger join fixed + backfilled 2026-07-29 (`7b9d4f2`):** sigma's switch to raw
numeric race_ids (verdict_loader migration `ed7d4a9`, 2026-07-25) made the
numeric→velo remap corrupt every New Build/Champion join — both models silently
recorded NO_DATA on all dates since 2026-07-14 while their scorecards existed and
matched 53/54. Join now matches raw ids against sigma first (remap is legacy
fallback only), a tripwire hard-fails the run instead of writing a ledger where a
loaded model joins zero races, and 13 dates (May 30 – Jul 27) were backfilled.
First honest cumulative table: Old VELO 25.9% (n=1527) · No-RPR 25.3% (n=1167) ·
New Build 15.8% (n=1152) · Champion 22.2% (n=383).

**Two lanes added 2026-07-29 (operator-approved):** `mp_*` = Mid-Price Specialist
shadow (scorer `run_midprice_shadow_today.py`, Step 9.1b, non-critical, band 3.0-10.0,
market-blind staging model) · `nbc_*` = New Build Lane C soft-label challenger (read
from the same two_lane_readiness report as Lane A). Both backfilled over 39 cached
pre-race racecard dates (retrospective scoring of pre-race data — clean, but labelled:
forward rows begin 2026-07-30). Honest first table (flat-stake top-pick, NO gate):
Old VELO -33.9% ROI · Midprice n=1296 SR=14.4% ROI=-32.8% · Lane C n=661 SR=16.9%
ROI=-15.7% · Champion -14.8%. Specialist v1 catches only 11% of VELO's mid-priced
misses (weak as a cure, genuinely independent: 16% pick overlap). Watch-gate:
**mp_prob>=0.30 → n=27 SR=48.1% ROI=-0.1%** (breakeven, tiny n — accumulate forward).

**Lane C promotion gate (operator-set 2026-07-29):** no promotion talk before
n>=1000 Lane C ledger races AND Lane C win-SR beats Lane A by >=2ppts on the same
races AND flat-stake ROI gap confirmed. Check with the cumulative table in Step 12B
output. Backtest AUC (0.7028) is NOT promotion evidence on its own.

**Midprice lane gate:** mp_prob>=0.30 subset must reach n>=150 before any verdict.
If SR>=40% holds there, escalate to operator for an EW-overlay decision; if it decays
toward base rate, retire the lane and return to feature work (issues #78/#80).

**MDS-heavy blend shadow lane (operator-approved 2026-09-13):** `MDS_HEAVY_SHADOW_V1`
re-ranks the same live components with sqpe_v17 .10 / MDS .90 / improvement 0
(`scripts/ops/run_mds_heavy_shadow_today.py`, morning Step 9.1c, non-critical; whole
field ranked into `canonical_model_scorecards`). Evidence:
`docs/research/WEIGHT_STUDY_2026_09_13.md` — rolling out-of-sample Jun–Sep (1,714 races)
+0.9 pts win SR, 95% CI [+0.1, +1.8], **ROI not better**; improvement_score took zero
weight in every fold. MDS is built on pre-race market features, so the lane leans to
favourites. It refuses to score unless `verdict_loader` resolves by `race_id` (the
generated_at fallback pulls other days' verdicts — see "Canonical backfill" below).
Forward rows begin 2026-09-14. **Gate: >= 300 forward races with results, then operator
decision.** Live weights unchanged. Track:
`select count(*) filter (where win), count(*) from canonical_model_scorecards where model_name='MDS_HEAVY_SHADOW_V1' and rank=1 and result_position is not null;`

## SUBSYSTEM TRUTH BOARD (audited 2026-07-29, all claims reproduced not assumed)

| Subsystem | Truth |
|---|---|
| Mid-price misses | 170 of 263 classified misses (65%) are `mid_priced_won` (median winner SP 4.8). Snapshot-verified on 152 of them: winner at VELO rank 2-3 in only 38%; **62% ranked 4th or deeper, median VP gap 0.234** — a genuine model blind spot on mid-priced runners, NOT a near-miss selection issue. Fix path is model/feature work (midprice specialist staging model exists at `models/sqpe_v17_midprice_specialist_staging/`, issues #78/#80, Track A module at tag `archive/2026-07-29/feature/issue-78-midprice-hunter-module`), not a pick-2 tweak. |
| LLM Council | **The council contains zero LLM calls** — `src/velo/council/agents.py` is deterministic rules (by design, Block 3 audit). It works when run: Jul 24 PASS_TO_LEARNING, Jul 25/26/27 WATCH_ONLY (SR below baseline those days — honest). Gap found+fixed 2026-07-29: council never ran Jul 19-26 (EOD Step 16b is non-critical and EOD didn't run); Jul 24-27 backfilled. Adding real LLM deliberation = new feature, operator decision (API cost + doctrine). |
| Deep Race Agent | Rule-based (no LLM). WORKING — produced v1+v2 for 2026-07-29 after the `7fc1da2` PDF-dir fix. |
| LLM Intel Briefs | LIVE 2026-07-29 (operator-approved, key installed): `scripts/ops/run_llm_intel_brief.py` via OpenRouter (`sk-or-*` key auto-routes; model `deepseek/deepseek-v4-pro`; `DEEPSEEK_API_KEY`/`DEEPSEEK_MODEL`/`DEEPSEEK_API_URL` in `.env`). Morning `--mode suggestions` (after Sidecar Stack in `run_full_raceday.py`) + night `--mode eod` (Step 16c in `run_full_raceday_eod.py`). Reasoning-model gotcha handled: max_tokens 5000, empty-completion refuses to write. First live brief 2026-07-29 verified evidence-cited. ARCHIVE_CONTEXT_ONLY_NOT_SCORING, no Supabase/Telegram. Output: `data/reports/llm_brief_{mode}_{date}.md/.json`. **Dashboard:** `/api/llm-brief` + LLM INTEL BRIEF panel; `/api/midprice-shadow` + MID-PRICE SPECIALIST SHADOW panel (green border = mp_prob>=0.30 watch-gate picks), both in `app/main.py` + `index.html`. |
| Mission Control | WORKING and honest. 2026-07-27: `source_truth=RP_MERGED_CLEAN`, `learning_gate_status=BLOCKED` (reasons: `GATE_COUNCIL_WATCH_ONLY`, `GATE_PIPELINE_TRUTH_MANUAL_RECOVERY_ONLY`). The field is `learning_gate_status`, not `learning_gate`. |
| Sidecars | Stack builder is `scripts/audit/sidecar_stack_operator_card.py` (Step 9.x, non-critical in `run_full_raceday.py`) — goes stale whenever mornings run manually/partially. Refreshed 2026-07-29 (6 stacks, OPERATOR_VISIBILITY_ONLY). Calibration pipeline blockers unchanged: course_id mapping + dist_f format. |
| Training | Live = sqpe_v17.1 (frozen). Staging, unpromoted: `sqpe_v17_midprice_specialist_staging`, `rpdc_specialist_staging`, `sqpe_v17_staging`. New Build Lane C (soft-label challenger, backtest AUC 0.7028 / SR +3.4ppts) is wired in the two-lane scorer and scoring daily; **promotion = operator decision, still open**. Honest ledger says New Build lane A = 15.8% vs Old VELO 25.9% (n=1152/1527). |
| Learning loop | Fixes 1-5+7 live; Fix 6 (G live flip) blocked until ≥2026-10-28 pending 3 months post-reset sigma. Gate pre-flight (Fix 3) now genuinely blocks: needs sigma PASS + council PASS_TO_LEARNING + MC OPEN. VCP-03 burn-in at 2/10, next append via Step 20B tonight. |

## CANONICAL MODEL TRUTH SPINE (added 2026-07-06, MODEL-TRUTH-01..04)

- Dirty/local runtime artifacts are evidence, not final truth.
- GitHub stores reviewed code, law, generated proof artifacts, and regression tests.
- Supabase canonical tables (`public.canonical_model_scorecards`, `public.canonical_learning_events`) are the operational truth source for model scorecards and learning events.
- Dashboard must read `canonical_model_scorecards` and `canonical_learning_events` for model/result/learning truth.
- Dashboard must not invent model truth from ad-hoc local JSON, stale sidecar outputs, or prose reports.
- Sigma remains result reconciliation truth, but model-rank and policy learning must join through canonical scorecard rows.
- No model claim is accepted unless backed by: `source_path`, `source_field`, `race_id`, `horse_id`, `rank`, `odds`, `result`, `policy_decision`, `stake_authorised`, `learning_class`.
- **Little Lady Rock 2026-07-05 is the regression anchor**: New Build Lane A/B rank 1, SP 41.0, policy `NO_EDGE`, `stake_authorised=false`, learning `VALUE_DISCOVERY_POLICY_BLOCKED`, no promotion.
- Any future dashboard panel that displays model truth must either read canonical endpoints, or be explicitly labelled runtime/local/non-canonical.

Canonical dashboard consumer endpoints (`scripts/ops/new_build_dashboard_server.py`, read-only, no Supabase writes):
- `GET /api/canonical-scorecard?date=YYYY-MM-DD`
- `GET /api/canonical-learning-events?date=YYYY-MM-DD`
- `GET /api/canonical-race-truth?date=YYYY-MM-DD&race_id=<race_id>`

**Mid-Price Specialist added to the canonical spine 2026-07-30** (operator-approved): `MIDPRICE_SPECIALIST_SHADOW` rows, whole in-band field per race ranked 1..n (not just the top pick, so rank-depth questions stay answerable), `stake_authorised=false`, `policy_decision=ARCHIVE_CONTEXT_ONLY_NOT_SCORING`. Before this it lived only in `model_comparison_ledger.csv` — the same "generated but never persisted" shape as the Champion gap fixed 2026-07-16. Verified 2026-07-30: 385 rows persisted, canonical total 1,412 across 11 model names.

Builders: `scripts/ops/build_canonical_model_scorecard.py`, `scripts/ops/persist_canonical_model_scorecard.py`, `scripts/ops/build_canonical_learning_events.py`. Law: `docs/current/MODEL_RESULT_REPORTING_LAW.md`. See also `docs/current/VELO_MODEL_SOURCE_MAP.md`.

**Pre-off evaluation contract (2026-12-17):** `CANONICAL_TRUTH_V3_PREOFF` requires each model's own timezone-aware prediction timestamp strictly before the official scheduled off (or an earlier verified actual off, when available). A pre-off odds timestamp is not proof that the model scored before the off. Unverified or late picks stay visible as audit evidence, not wins, losses, denominators or learning events. A verified non-runner is void; an unmatched horse is unresolved, never a miss. Legacy scorecards and learning records are retained as written, not retrospectively certified. The 17 December EOD replay is on hold.

**Wired into the daily pipeline 2026-07-16.** Before this date, `canonical_model_scorecards` stopped dead at 2026-07-07 (2,511 rows) because the build+persist steps existed but were never called from `run_full_raceday.py` — New Build and Champion Intent were producing genuine daily pre-race scorecards that simply never reached the canonical join, so Multi-Model Sigma reported `n/a` for both every day regardless of real performance (root-caused in the RACE-DAY-15 forensic PR, `SCORECARD_GENERATED_NOT_PERSISTED`). `run_full_raceday.py` now runs `build_canonical_model_scorecard.py --date` then `persist_canonical_model_scorecard.py --date --csv <path> --execute` as its final two steps, every morning, non-critical (won't block the day on failure, but should not silently stay broken either — check `data/reports/canonical_model_scorecard_{date}_audit.json`'s `sources_missing` field daily).

Also fixed the same day: `build_canonical_model_scorecard.py` never had a Champion Intent Shadow block at all (not just "never called" — the model type didn't exist in the builder's source). Added a block reading `data/reports/intent_shadow_scorecard_{date}.csv`, joining results by horse name the same way New Build does, tagged `CHAMPION_INTENT_SHADOW`, `stake_authorised=false`, `dashboard_visible` read from the source CSV's own field, `policy_decision` carrying the row's `trust_policy` (`ARCHIVE_CONTEXT_ONLY_NOT_SCORING`). This does **not** change Champion Intent's promotion eligibility, staking authority, or trust policy — it only means its real daily performance is now measured and visible instead of silently dropped.

## STANDARD DAILY OPERATION (added 2026-07-08 — supersedes ad-hoc manual Steps 1-9.6)

**This is now mandatory, not optional, and not something the operator should have to ask for.** Before 2026-07-08, each of Steps 1-9.6 required a separate manual command, and in practice most days only Step 9 (core scoring) actually ran — New Build, Champion Intent Shadow, and RPDC sat empty for days at a time because nobody ran the rest. This is now one command, and it is scheduled.

### The one command
```
PYTHONPATH=. python scripts/ops/run_full_raceday.py --date YYYY-MM-DD --execute
```
Runs, in order: RP session health check (fails fast with the exact fix command if the
login is dead) → Steps 1-3 (live racecard capture) → Steps 4-5 (parse/validate) → Step 6
(New Build current-card feed) → Step 8.5 (RPDC) → Step 9 (live scoring — **idempotent**,
skips and never overwrites if today's `velo_verdicts` already exist) → Steps 9.1-9.6
(paper intelligence overlays) → New Build two-lane score → Champion Intent Shadow
(features + scorecard). Writes a per-day report to
`data/reports/run_full_raceday_YYYY_MM_DD.json` listing pass/fail per step.
Non-critical step failures do not stop the chain; critical ones (capture, parse,
validate, scoring) do.

### VELO IS STARTED MANUALLY BY THE OPERATOR (operator ruling, 2026-08-02)

**There is no automated race-day start. The operator commands the day.**

```
PYTHONPATH=. venv/bin/python scripts/ops/run_full_raceday.py --date YYYY-MM-DD --execute
```

Run it whenever the operator decides — the pipeline no longer waits on a clock.
`--date` and `--execute` are both required (argparse `required=True`; invoking the
script bare exits 2). Add `--allow-missing-pdfs` when the RP sheets are not in the
inbox; add `--skip-capture` only when the racecard injection for that date already
exists.

**Scheduled tasks (re-automated 2026-08-31, operator-requested):**

| Task | Trigger | Runs | State |
|---|---|---|---|
| `VELO Dashboard` | At logon | `dashboard_start.bat` → `dashboard_start.sh` → `app.main:app` | ENABLED |
| `VELO_Raceday_Morning` | Daily 07:00 | `velo_daily.sh morning` → `run_full_raceday.py` (Steps 1–9.6) | **ENABLED** |
| `VELO_Raceday_EOD` | Daily 22:00 | `velo_daily.sh eod` → `run_full_raceday_eod.py` (Steps 10A–21, incl. daily passport bank refresh) | **ENABLED** |
| `VELO_Raceday_0700` | (was daily 07:00) | `run_full_raceday_scheduled.sh` | DISABLED 2026-08-02, superseded |

`scripts/ops/velo_daily.sh` is the single entrypoint for both. It exists because
every failure below actually happened and cost race days:

- **Battery.** Both new tasks are registered with `AllowStartIfOnBatteries` and
  `DontStopIfGoingOnBatteries`. The 2026-08-02 task had the defaults, so an
  unplugged laptop meant no start at 07:00 and a kill mid-capture.
- **Exit codes.** The wrapper ends in an explicit `exit "${RC}"`. The deleted
  `VELO Raceday Pipeline` task reported `Last Result: 0` for weeks while
  exiting 2, because a `.bat` swallowed the code. Verified 2026-08-31: a failed
  run now surfaces as `Last Result: 2`.
- **Dead RP session.** Both phases probe `check_rp_session_health.py` before
  anything expensive and abort with a toast rather than burning the capture
  window against a logged-out profile.
- **Late starts.** `StartWhenAvailable` catches up a missed firing. A morning
  run beginning at or after 10:00 is flagged `LATE_START` and warns, because RP
  drops a course from its index once it finishes racing — that coverage is
  unrecoverable, and the old failure was that nothing said so.
- **Silence.** Each run writes `data/reports/velo_daily_status.json` with phase,
  date, outcome and finish time, so "did it run?" is answerable without reading
  logs, and a phase that stops firing shows as a stale timestamp.
- **Sleeping laptop (fixed 2026-09-13).** `StartWhenAvailable` only catches a
  missed run up when the machine next wakes; it never wakes it. Week of 07 Sep the
  morning started 10:10 (09), 10:00 (10), **not at all** (12) and 11:05 (13) — the
  09th and 12th produced no predictions. Both tasks now have `WakeToRun=true`, and
  the Balanced plan's *Allow wake timers* is **Enable on AC** (it was Disable on AC
  and DC, so `WakeToRun` alone would still never have fired). DC is deliberately
  left Disabled: no self-waking in a bag on battery. So the laptop must be plugged
  in and asleep (not shut down) at 07:00 / 22:00. Verify:
  `schtasks.exe /Query /TN VELO_Raceday_Morning /XML | grep WakeToRun` and
  `powercfg.exe /q SCHEME_CURRENT SUB_SLEEP RTCWAKE` (expect AC index `0x1`).
- **Phase collision (fixed 2026-09-13).** Waking after missing both phases makes
  Task Scheduler fire the morning AND the caught-up EOD in the same second
  (13 Sep, 11:05:16). Both drive the one Firefox profile; the EOD's auto-login won
  it and the morning died on "Firefox is already running". `velo_daily.sh` now
  takes `flock /tmp/velo_daily.lock` before the session probe. A caught-up EOD
  sleeps 90s first so the morning wins (cards vanish, results do not); a phase
  that cannot get the lock within `VELO_LOCK_WAIT_SECS` (default 7200) exits 3
  with `ABORTED_LOCKED` and a Telegram alert. Any manual capture against the
  profile should take the same lock: `flock -w 600 /tmp/velo_daily.lock <cmd>`.

Per-day log: `data/reports/velo_daily_YYYY-MM-DD.log`.

**No GitHub Actions schedule remains.** `VELO Nightly EOD Learning` (cron
`15 23 * * *`) was deleted 2026-08-31: it invoked
`scripts/ops/ensure_daily_learning.py`, which had been moved to
`archive/dead_scripts/`, so every run since died on `No such file or
directory` while still uploading 538 artifacts. It failed every night for at
least a fortnight and nobody was told, which is the same class of fault as the
scheduler that reported green while executing nothing — a job whose only
output is a red tick nobody reads is indistinguishable from no job at all.
`VELO Score Daily` was already disabled. The two Windows tasks are now the
only things that start VELO, as this file has always claimed.

**The automation is inert until the RP session is restored.** As of 2026-08-31
the probe returns `SESSION_LOGGED_OUT`, so both tasks abort by design. Restore
with (headed browser, log in by hand, let it close itself):

```
cd /mnt/c/Users/puror/velo-oracle-prime
PYTHONPATH=. venv/bin/python scripts/ops/racing_post_account_collector.py init-login --execute
PYTHONPATH=. venv/bin/python scripts/ops/check_rp_session_health.py   # expect status PASS
```

Note the venv: system `python3` has playwright 1.60 (firefox-1522) and cannot
open a profile last written by the venv's 1.61 (firefox-1532) — it fails with
"profile was last used with a newer version", which looks like a broken profile
and is not one.

Verify with `schtasks.exe /query /fo CSV | grep -i velo`. Nothing else can start VELO:
WSL crontab has zero job lines, no systemd timers, and Railway runs only the dashboard.

**Why the 07:00 automation was abandoned rather than repaired.** It was unreliable in a
way that silently cost race days, and the cause was environmental, not fixable in code:
- `Power Management: Stop On Battery Mode, No Start On Batteries`. On a laptop, that
  means unplugged at 07:00 → never starts; unplugged mid-run → **killed mid-capture**.
- `Logon Mode: Interactive only` — needs a logged-in session.
- Measured firing times from `data/reports/run_full_raceday_cron.log`:
  `07-30 07:00:01` · `07-31 **09:52:29**` · `08-01 07:00:01` · `08-02 **11:08:56**`.
  Two of four were hours late. `StartWhenAvailable` catches up a missed 07:00, but a
  catch-up at 11:08 lands after cards have started — and RP drops a course from its
  index once that course finishes racing, so the coverage is gone permanently.

Task definition backed up at `data/_quarantine/VELO_Raceday_0700_task_backup_20260802.xml`.
Re-enable with `schtasks.exe /change /tn "VELO_Raceday_0700" /ENABLE` if ever wanted.

**A third task was deleted 2026-08-02: `VELO Raceday Pipeline`** (weekly 09:00 →
`raceday_auto.bat`). It invoked `run_full_raceday.py` with **no arguments**, so it
exited 2 every time it ever fired — while Task Scheduler recorded `Last Result: 0`,
because the `.bat` does not propagate the exit code. A second scheduler reported green
while executing nothing. Backup:
`data/_quarantine/VELO_Raceday_Pipeline_task_backup_20260802.xml`.

The earlier WSL crontab (2026-07-08) fired ZERO times on 2026-07-28/29 and lost
2026-07-28 permanently; removed 2026-07-29 (backup
`~/velo_crontab_backup_2026_07_29.txt`).

**The operator now owns the timing, so the operator owns the timing constraint below —
it is the one thing manual control does not remove.** Not a cloud agent either: the
pipeline needs the local RP browser session and `.env`, which no cloud sandbox has.

### The timing constraint is hard, not a preference
Confirmed 2026-07-08: Racing Post's live `/racecards/{date}` index page drops a course
entirely from the listing once that course's whole card has finished racing. Running
live capture late in the day (e.g. mid-afternoon) permanently loses RPDC/New Build/
Champion Intent Shadow coverage for any course that raced before the capture — there is
no way to recover it afterward, the source page itself stops listing the course.
Catterick and Yarmouth were lost this way on 2026-07-08 (12 of 33 races). **This is why
the cron fires at 07:00, before the first UK race of the day.**

### RP session health — checked automatically now
`scripts/ops/check_rp_session_health.py` — a ~2-second live probe of the saved browser
profile's login state (fetches one horse-profile page, checks the real `isLogged` flag).
Wired into `scripts/ops/velo_session_start_check.py` as check #11, and into
`run_full_raceday.py`'s pre-flight. Root cause it exists: on 2026-07-08 a dead session
caused 92% capture failure (146 attempts, only 11 real successes) before anyone noticed
— now caught in 2 seconds instead of after hundreds of wasted requests. If the session
is dead, fix is interactive and cannot be automated (RP login requires a human to type
credentials into a real browser window):
```
python scripts/ops/racing_post_account_collector.py init-login \
  --profile-dir data/browser_profiles/racing_post_account_firefox \
  --execute --wait-seconds 90
```
Use `--wait-seconds` (not the old blocking `input()` prompt) when invoking through a
non-interactive pass-through session (e.g. Claude Code's `!` prefix) — `init-login`
auto-detects a non-TTY stdin and waits a fixed window instead of hanging on `EOFError`.

### PDF sheets are auto-ingested now (added 2026-07-30)
`scripts/ops/auto_ingest_pdf_inbox.py` runs inside `run_full_raceday.py`
immediately **before** the scoring readiness gate. It discovers the six RP
sheets per venue by venue+date from the filename contract
(`{VENUE}_{YYYYMMDD}_00_00_F_{SHEET}_{TYPE}_{Course}.pdf`), stages them to
`data/incoming_pdfs/{date}/`, and ingests per venue. Inbox folder:
`VELO_PDF_INBOX` env var, default
`/mnt/c/Users/puror/OneDrive/Documents/horses for courses`.
Root cause it exists: the 07:00 scheduled run self-blocked at the readiness
gate on **every** automated morning (2026-07-24, 07-25, 07-30) purely because
the copy+ingest was manual. Non-critical by design — if the sheets are not
downloaded yet, the gate still blocks exactly as before; this removes the
manual work, it does not weaken the gate. Report:
`data/reports/auto_pdf_ingest_{date}.json`.

### Which models need which data source — stop guessing
| Model | Needs live RP capture? | Needs passport bank? | Needs PDF ratings sheets? |
|---|---|---|---|
| MAIN_VELO_PRIME / OLD_VELO_WIN/PLACE/LONGSHOT | Yes (or PDF fallback) | No | Optional, additive context only |
| SQPE_NO_RPR_SHADOW (No-RPR) | Yes (or PDF fallback) | No | No |
| NEW_BUILD_LANE_A/B/C | **Yes, live capture only — PDF fallback does not work** | **Yes** (join by `horse_rp_uid`) | No |
| NEW_BUILD_POLICY_V1 | Yes, live capture | Yes (via New Build lanes) | No |
| CHAMPION_INTENT_SHADOW | **Yes, live capture only** (needs `data/racecards_{date}_standard.json`) | Indirectly — uses `data/race_shape/form_history_*.json`, built from the same horse-profile scrapes as the passport bank | No |
| RPDC (release-signal layer, all lanes read it) | **Yes, live capture only** (`build_rpdc_daily.py` reads the exact injection JSON) | No | No |

**PDF ratings sheets (F_0010/0011/0012/0015/0016/0032) are a supplementary/fallback
source, not a substitute for live capture.** They feed Old VELO and No-RPR fine (via
`ingest_racecard_pdfs.py` → `racecard_merged`), but New Build, Champion Intent Shadow,
and RPDC all structurally require the live browser-injection racecard (real RP
race_ids/horse_uids), and none of them have a PDF-sourced fallback path. A PDF-only day
(like 2026-07-04 and the morning of 2026-07-08) will score Old VELO/No-RPR cleanly and
leave the other three lanes permanently blank for that day.

### Local-only data now has a Supabase home (2026-09-13, operator-approved)

Migration `supabase/migrations/20260913_001_velo_daily_artifacts.sql` (RLS on,
service_role only) created, and `scripts/ops/persist_daily_artifacts.py` backfilled
(counts read back and matched):

| Table | Source | Rows at backfill |
|---|---|---|
| `velo_council_runs` | `data/council_runs/` | 66 |
| `velo_mission_control` | `data/mission_control/` | 67 |
| `velo_model_comparison_ledger` | `data/model_comparison_ledger.csv` (`model_comparison` is an unrelated aggregate) | 2,274 |
| `new_build_horse_passports` | `data/new_build/passports/horse_passports_v1.jsonl` | 13,062 |
| `velo_report_artifacts` | LLM briefs, midprice/MDS shadow packets, three-option card, RPDC gate card, verdict backups, doctrine scorecard, sidecar stack | 236 |

`velo_learning_events` (stopped 2026-05-22) got the runner's 2,126 events for 59 dates.
**Seven `app/main.py` routes read local files only and therefore served stale or 404 on
Railway** (`/api/llm-brief`, `/api/midprice-shadow`, `/api/old-velo-verdicts`,
`/api/doctrine-scorecard`, `/old_velo_three_option_card_latest.json`,
`/rpdc_gate_card_latest.json`, `/sidecar_stack_latest.json`). They now go through
`_report_artifact()`: Supabase row and local file both read, the newer one served —
verified identical payloads with the local file removed from the lookup. On Railway the
Supabase row always wins (a git checkout makes every stale tracked file look newest). Live on
Railway since 2026-09-13 (`8bb4eae`) — see the Railway section.

**Canonical backfill 2026-09-13:** 23 dates (May 27 – Jul 15) written, 19,965 scorecard
rows / 19,963 learning events, every MAIN_VELO_PRIME race verified to belong to its
date. 12 dates were written then **deleted** (05-23/24/25, 06-02/05/06/07/19/20/23/28,
07-10): `load_verdicts()` had no racecard cache for them, fell back to generated_at, and
pulled up to 971 other days' rescored verdicts under each date. Pre-existing canonical
rows for **07-24 (55), 07-27 (35), 07-31 (49)** contain races whose `velo_race_truth`
date differs — not touched, cause unconfirmed. `build_canonical_learning_events.py` now
collapses duplicate conflict keys and exits 1 on a failed write (06-10 had lost all 755
events while exiting 0).

**racing_horse_runs backfill 2026-09-13:** 10 dates, 5,153 rows (05-09/10/12/13/14/15,
05-31, 06-05, 06-14, 06-20), each matched to the source file's race/runner/max-position
counts. Skipped: 05-16 (`pdf_*` race ids, 70 runners without ids), 05-18 (`RP_*` slug ids),
06-24 (23 of 38 pages unparsed, implausible fields). `ingest_results_to_horse_runs.py` now
prefers `horse_rp_uid` and reads `distance_f`/`race_class` — distance and class were NULL
on every RP-era row. Existing non-canonical id styles still in the table: `RP_*` 05-19
(311), `rp_*` 05-23→06-04 (1,796), `pdf_*` 05-17 (257).

### Dashboard — `app/main.py` is the only server to run

Two FastAPI apps serve the identical static `app/static/dashboard/index.html` but with
**different route sets**, so whichever one is running determines which panels work.
This is not theoretical: it made the Champion Intent panel show "No Champion Intent
data" for a full session on 2026-07-08, because the frontend's `/api/model-suggestions`
call only existed on the server that wasn't running.

- **`app/main.py` — canonical. Run this one.** Port 8000. UI at `/dashboard` (the
  root `/` returns the API index JSON, not the page).
- **`scripts/ops/new_build_dashboard_server.py` — never run standalone.** It is kept
  only because `app/main.py` imports its `fetch_canonical_scorecard` /
  `fetch_canonical_learning_events` / `_remap_numeric_race_ids` helpers.

Three routes exist **only** on the non-canonical server and 404 on `app/main.py`:
`/api/deep-race-agent`, `/api/radical-shadow`, `/api/health`. Today's `index.html`
calls none of them (those panels are unwired), so nothing is visibly broken — but any
panel wired to them will 404 against production. Reproduce the diff with:
```
comm -13 <(grep -oE '@app\.(get|post)\("/[^"]+' app/main.py | sed 's/.*"//' | sort -u) \
          <(grep -oE '@app\.(get|post)\("/[^"]+' scripts/ops/new_build_dashboard_server.py | sed 's/.*"//' | sort -u)
```

**Launch (2026-08-02):** the `VELO Dashboard` logon task runs
`scripts/ops/dashboard_start.bat` → `scripts/ops/dashboard_start.sh`, which frees port
8000 and starts `app.main:app` with `load_dotenv()` first. Until 2026-08-02 that `.bat`
launched `new_build_dashboard_server.py` — **every logon started the forbidden server**,
so whether the dashboard was correct depended on whether the logon task or a manual
launch won. That is the mechanical cause of panels "randomly" showing nothing.

`load_dotenv()` is mandatory: plain `uvicorn app.main:app` or `python app/main.py` does
not load `.env` and fails Supabase schema verification at startup, because neither the
module nor its `__main__` block calls it. Manual equivalent:
```
PYTHONPATH=. python -c "from dotenv import load_dotenv; load_dotenv(); import uvicorn; uvicorn.run('app.main:app', host='0.0.0.0', port=8000)"
```
Startup takes **~27s** (Feast Feature Store init) before it binds; the `.bat` opens the
browser immediately, so at logon the first page load can fail and needs a refresh.

Launch with:
```
PYTHONPATH=. python -c "from dotenv import load_dotenv; load_dotenv(); import uvicorn; uvicorn.run('app.main:app', host='0.0.0.0', port=8000)"
```
(plain `uvicorn app.main:app` or `python app/main.py` will NOT load `.env` first and
will fail Supabase schema verification at startup — neither the module nor its
`__main__` block calls `load_dotenv()` itself.)

### Bugs fixed 2026-07-08 (worth knowing if similar symptoms recur)
- `run_results_sigma.py` `COURSE_ALIASES` had no `trm`→`tramore` entry — silently failed
  the course+time join for every Tramore race (would have blocked a whole day's Sigma
  under the 95% completeness gate). Check this table first if a specific course's races
  show `NO_RESULT_MATCH` despite results existing.
- `racing_post_account_collector.py`'s capture manifest was written once at the end of a
  batch, not incrementally — a killed/timed-out process lost all resumption progress,
  causing repeated re-attempts of the same URLs across "successful" resumed runs. Fixed:
  manifest now writes after every single capture, and the write itself is atomic
  (temp-file + `os.replace`) so a kill signal mid-write can never truncate it to 0 bytes.
- `app/main.py`'s `/api/dashboard-truth` `a_supabase` block used `pipeline_runs.completed_at`
  (real column is `finished_at`) and `velo_verdicts.date` (no such column — use
  `race_id LIKE '%YYYYMMDD%'`), plus read `SUPABASE_KEY` (anon key, blocked by RLS on
  `velo_verdicts`) instead of `SUPABASE_SERVICE_ROLE_KEY`. All three silently produced
  `SUPABASE_UNAVAILABLE`/wrong counts instead of erroring loudly. Fixed.
- `run_results_sigma.py` had no way to suppress Telegram — added `--no-notify` (mirrors
  `run_prime_today.py`'s existing flag). Use it for any investigative/backfill Sigma run;
  omit it for the real nightly Step 12, which is the one case the locked Telegram format
  is meant to fire for.

## THE ONE COMMAND, MORNING AND EVENING (added 2026-07-25 — closes the entrypoint census)

Two canonical scripts now cover the entire race day, chosen after live-testing every
candidate against real 2026-07-24 data (see `data/reports/runtime_entrypoint_census_*`
and project memory for the full comparison):

- **Morning:** `scripts/ops/run_full_raceday.py` — Steps 1-9.6 (capture, RPDC, live
  scoring, paper intelligence overlays). Live-tested: 17/17 steps PASS.
- **Evening:** `scripts/ops/run_full_raceday_eod.py` — Steps 10A-20 (results capture,
  sigma reconciliation, full learning loop). New, built 2026-07-25 as the companion to
  the morning script — codifies the exact sequence already run by hand, successfully,
  twice the same week. Live-tested: 12/12 steps PASS.

`scripts/ops/velo_daily_harness.py` is confirmed **BROKEN — DO NOT USE**: its `ROOT`
path resolves one directory too high, silently pointing `DATA`/`SCRIPTS` at the wrong
location. `velo_race_day_button.py`, `run_velo_closed_loop_daily.py`, and
`new_build_race_day_readiness.py` each cover only a partial slice of the day (morning-only,
EOD-audit-only, and read-only readiness-check respectively) — none of them is a real
alternative to the two scripts above.

**One hard caveat on the morning script, found only by actually running it twice on the
same day**: do not rerun `run_full_raceday.py` after race results already exist. Its
Radical Shadow and Tri-Lane Agent Review steps silently degrade into uniform, wrong
output (an entire day's decisions collapsing into one repeated label) while still
reporting PASS — likely because they depend on live market/odds-band data that's no
longer available once results are in. Caught, reverted, not yet fixed at the source; if
you need to re-verify a day, use `run_full_raceday_eod.py`'s steps (all confirmed
idempotent-safe) or check individual report files by hand, not a second morning-script run.

### The `generated_at` write-date-vs-race-date bug class (fixed everywhere, 2026-07-23/25)

`velo_verdicts.generated_at` is write-time, not race-date. Scoring the evening before
race day (the normal, manual operating pattern — see STANDARD DAILY OPERATION above)
stamps `generated_at` under the wrong calendar day, so any query filtering by
`generated_at` for "today's" date silently returns nothing. `race_id` correlates to the
actual race date instead, via the local RP racecard cache for that date.

This exact bug was independently hand-copied into **12 separate scripts** across this
codebase before anyone noticed the pattern — dashboard endpoints, operator cards, sigma
variants, audit/backtest tools, and the daily truth watchdog whose entire job is proving
whether a day scored (which it couldn't, correctly, until fixed).

> **CORRECTION 2026-08-01 — this section previously read "All 12 are fixed." That was
> false, and it is the most expensive false claim in this document.** The `ed7d4a9`
> migration fixed the 12 scripts it touched. It did **not** touch several others that
> carry the identical signature, and readers trusted the sentence instead of grepping.
> Confirmed by sweep (`grep -rln "generated_at=gte\|generated_at\.startswith"` cross-checked
> against `grep -c verdict_loader`):
>
> | Script | State |
> |---|---|
> | `run_results_sigma.py` (Step 12, the MAIN sigma) | **was never migrated** — aborted a whole race day with `Predictions loaded: 0`; fixed `db8622b` |
> | `build_canonical_model_scorecard.py` | **was never migrated** — persisted zero `MAIN_VELO_PRIME` rows; fixed `007c3a0` |
> | `prove_supabase_persistence.py` | fixed `2026-08-02` — was reporting `supabase=0` on a day with 49 rows |
> | `check_rpdc_integrity.py` | fixed `2026-08-02` — now counts 49 for 2026-07-31 (was 0) |
> | `audit/velo_ops_check.py` | fixed `2026-08-02` — now `PASS rows: 49` (was 0) |
> | `velo_daily_harness.py` | fixed `2026-08-02` (its `ROOT` bug also corrected, but it stays **DO-NOT-USE**) |
>
> **Three scripts matched the grep but are NOT this bug — do not "fix" them:**
>
> | Script | Why generated_at is correct there |
> |---|---|
> | `audit/audit_railway_supabase_run_status.py` | Its entire purpose is comparing UK (03:00Z-03:00Z) vs UTC write windows to audit *when Railway wrote rows*. Write time is the subject. Changing it would destroy the tool. |
> | `velo_morning_cockpit.py` | `_window()` is a rolling **48-hour lookback**, not a per-date filter. Different semantic; imprecise for race-date questions but not the documented bug. |
> | `velo_signal_tracker.py` | Queries `velo_post_race_reviews` (a different table) as a fallback, not `velo_verdicts`. |
>
> Callers needing only a WHERE clause (count probes, integrity checks) should use
> `verdict_loader.race_id_filter(date)`, which returns `None` when no local racecard
> cache exists — that is the signal to report **UNVERIFIED**, never a confident zero.
>
> `ed7d4a9` migrated `run_multimodel_sigma.py` (Step 12B), **not** `run_results_sigma.py`
> (Step 12). Two different files, confusingly similar names. Do not read "sigma was
> migrated" as covering both.
>
> **Never trust a "N scripts fixed / all fixed" claim in this file again — run the grep.**

> **`prove_supabase_persistence.py` — FIXED 2026-08-02.** Law 6 below names it as *the*
> tool for verifying Supabase is the system of record, and it had been filtering
> `velo_verdicts` by a same-day `generated_at` window — so for any day scored outside its
> own calendar date it reported the database empty when it was full. Live proof of the
> defect: for 2026-07-31 — a day with 49 verdicts genuinely in Supabase, which sigma
> loaded, the canonical builder read, and the dashboard served at that same moment — it
> returned `FAIL / NO_VERDICTS_FOR_DATE / COUNT_MISMATCH local=49 supabase=0`. After the
> fix the same command returns **PASS**. It now selects by race_id membership and reports
> `UNVERIFIED_NO_RACECARD_CACHE` when the race_id set cannot be established, rather than
> emitting a confident zero. **A verification tool returning a false negative is worse
> than no tool** — it sends the reader hunting a gap that does not exist.

**Use `src/velo/verdict_loader.load_verdicts(date_str, select=...)` for any new code that
needs "today's verdicts."** It tries race_id membership first, falls back to
`generated_at` only if the local racecard cache is missing (treat that as a signal
something else is wrong, not a normal path), then a local JSON backup as a last resort.
Returns `(rows, method)` so callers can tell when they hit a degraded path. Tested
(`tests/test_verdict_loader.py`, 9 tests) specifically to catch a regression back to
`generated_at`-first querying before it ships again. If you are about to write
`.gte("generated_at", ...)` or `generated_at.startswith(date_str)` — stop, that is the
bug signature, use the shared module instead.

## EW Tracking (added 2026-06-22)
EW_CANDIDATE flag now tracked in sigma and multimodel ledger. `run_results_sigma.py` emits `ew_outcome` per verdict. `run_multimodel_sigma.py` includes `velo_ew_outcome` column.

## Dashboard Race Cards (added 2026-06-22/23)
- Product badge (WIN/E-W/VISION/PASS) on Old VELO race cards (`DASH-01`)
- Old VELO three-option card (WIN/PLACE/LONGSHOT role assignment) wired into full pipeline (`c33cece`)
- New Build lane join bug fixed 2026-07-18: `_build_governed_card_from_live_snapshots()`
  in `new_build_dashboard_server.py` was remapping New Build's race_id to the wrong
  scheme before joining live snapshot rows (which use plain numeric race_id already) —
  broke the join 100% of the time, showing "No New Build data" every day. `app/main.py`'s
  production governed-card was never affected (dual-keyed already).
- `/api/plot-conviction` (High-Conviction PDF Picks panel) wired 2026-07-18: reads
  postdata_score/plot_conviction from `racecard_merged`, joined with Deep Race Agent's
  verdict. Frontend panel existed as a dead placeholder before this.

## LEARNING LOOP AUDIT — 2026-07-28 (7-Block Analysis)

Full deep-dive into why the learning loop does not affect predictions. Root causes, current state, and ordered fix queue. **Do not implement fixes out of order** — dependencies run bottom-up (calibration → VCP-03 → gates → council → shadow mode lift).

### Block 1 — Runner Blast Radius
`nightly_eod_learning_runner.py` is called ONLY from `run_full_raceday_eod.py` Step 20 as a non-critical subprocess. Risk of changing it: **LOW**.

### Block 2 — Sentient State → Scoring Path
The path EXISTS and is wired — but gated off by env var.

`velo_prime_ensemble.py` loads `data/sentient_state.json` at module import. `_g_shadow_adjustment()` computes a probability multiplier per runner using `doctrine_strengths`, `appetite_state`, and `emotion_laws`. At line 419: `if not _G_SHADOW_MODE: self.velo_prime_prob *= g_mult` — the live path exists but never fires.

**Gate:** `_G_SHADOW_MODE = os.getenv("VELO_G_SHADOW_MODE", "shadow").lower() != "live"` — defaults to `True` forever. Nothing currently sets `VELO_G_SHADOW_MODE=live`.

**G has been evolving** (3,466 races observed, authorized live state update 2026-07-26):
```
LAY_THE_STORY:  0.080  (hammered down from 1.0)
SHADOW_TRACKING: 0.080
ENGINE_SUPREMACY: 1.000  (never fired — no code path triggers it)
TOP_4_ON_DANGER: 8e-20  (dead)
VETP_ECHO:      0.161
[6 other doctrines at 1e-3 to 1e-13 — effectively dead]
aggression_level: 0.30  (floor — repeated losses)
recent_profit[-5]: [-1,-1,-1,-1,-1]
emotion_laws: 50 pain + 50 anger + 50 triumph rules
```
**Backtest result (Fix 5, 2026-07-28):** 1,746 races analysed. **100% in STRONG_DAMPEN (<0.80)** — zero amplify cases. Root cause: STRONG_DOCTRINES loop fired on EVERY race when strength < 0.5 (no race condition), adding "LAY_THE_STORY"+"SHADOW_TRACKING" to doctrines_fired unconditionally, trapping them in a death spiral to 0.08.

**Doctrine collapse fixed (2026-07-28, commit `de0c2ea`):** `_g_shadow_adjustment()` rewritten with principled firing conditions: LAY_THE_STORY fires only when MDS > 0.55; SHADOW_TRACKING fires only when SP ≥ 10.0. Both state files reset to 0.5 (neutral). Multiplier distribution immediately after fix: 32/35 races at 1.0x, 3/35 at 0.93x (high-MDS favs), avg 0.994x — vs 35/35 at 0.516x before.

**Fix 6 condition:** `VELO_G_SHADOW_MODE=live` requires 3+ months of post-reset sigma data showing doctrinemultiplier variation with positive win-rate signal. Not before 2026-10-28 at earliest. Backtest script: `scripts/analysis/g_shadow_backtest.py`.

### Block 3 — Council Independence
The council (`src/velo/council/agents.py`) is deterministic rule-based — 5 agents checking flatline, contamination, sigma SR, run IDs, mid-price — **with zero LLM calls**. It is genuinely independent of the learning runner. PrimeChair synthesizes to `PASS_TO_LEARNING` / `QUARANTINE_DAY` / `WATCH_ONLY`.

**Bug fixed (Fix 4, 2026-07-28):** `_finalize()` in `nightly_eod_learning_runner.py` previously wrote `"council_verdict": verdict` — copying its own PASS/FAIL into the council audit file. Now reads `data/council_runs/council_run_{self.date_str}.json` and extracts the actual `council_verdict`. Also adds `council_source` field to the audit trail. Combined with Fix 3 (gate pre-flight), the runner now cannot proceed unless the real council file exists and reads `PASS_TO_LEARNING`.

### Block 4 — Gate Enforcement
Zero of 12 gate conditions (LEARNING_ADMISSION_GATE.md) are enforced in runner startup code. The runner opens `run()` with no gate check. `learning_allowed: True` hardcoded on every event. The gate document itself acknowledges this: "Today this gate is procedural."

**Fixed (Fix 3, 2026-07-28):** Pre-flight added at top of `run()` in `nightly_eod_learning_runner.py`. Checks:
1. `data/sigma_results/sigma_results_{date}.json` exists and `sigma_status == "PASS"`
2. `data/council_runs/council_run_{date}.json` exists and `council_verdict == "PASS_TO_LEARNING"`
3. `data/mission_control/{date}_mission_control.json` exists and `learning_gate == "OPEN"`

Any failure returns `FAIL_GATE_BLOCKED` without touching sentient state.

### Block 5 — VCP-03 Burn-In
**FIXED 2026-07-28.** `build_vcp03_burn_in_log.py` was never wired into daily pipeline. Now runs as Step 20B in `run_full_raceday_eod.py`. Days 2–28 (July 2–27) are permanently lost — heartbeat file overwrites daily, no history. Count restarts from July 28 at 0/10.

### Block 6 — Calibration Threshold
`_classify_loss()` in `nightly_eod_learning_runner.py` line 105:
```python
if prob > 0.35: return "CALIBRATION_ERROR"
```
VP ≥ 0.30 is the system's definition of "high confidence". Classifying all VP > 0.35 losses as `CALIBRATION_ERROR` catches 57–85% of all losses — most normal picks, not genuinely overconfident ones. This floods G's pain rules with calibration signals that aren't meaningful.

**Fix: raise threshold to VP > 0.55.** At VP > 0.55 the model is making a genuinely high-conviction claim. Losses there are true calibration errors.

### Block 7 — Idempotency
**NOT BROKEN.** Separate audit files for shadow (`playbook_g_nightly_audit_{date}.json`) and live (`playbook_g_live_nightly_audit_{date}.json`) are intentional. Both adapters correctly block duplicate runs for the same date using date-scoped key files. No action needed.

### Fix Order (dependency-safe)
| Priority | Fix | File | Status |
|---|---|---|---|
| 1 | VCP-03 wire-in | `run_full_raceday_eod.py` Step 20B | **DONE** `1f39fcf` |
| 2 | Calibration threshold 0.35→0.55 | `nightly_eod_learning_runner.py` line 105 | **DONE** `f8fe12f` |
| 3 | Gate pre-flight (sigma + council + MC) | `nightly_eod_learning_runner.py` top of `run()` | **DONE** `38023e6` |
| 4 | Runner reads actual council verdict | `nightly_eod_learning_runner.py` `_finalize()` | **DONE** `6f6b073` |
| 5 | Backtest G shadow multipliers vs sigma | `scripts/analysis/g_shadow_backtest.py` | **DONE** `c57e555` — VERDICT: all 1,746 races in STRONG_DAMPEN, Fix 6 BLOCKED |
| 6 | Flip `VELO_G_SHADOW_MODE=live` + reset doctrine strengths | `.env`, `app/main.py`, doctrine reset | **BLOCKED** — post-reset, needs 3+ months data (earliest 2026-10-28) |
| 7 | Fix doctrine collapse + state reset | `src/intelligence/velo_prime_ensemble.py`, `data/sentient_state*.json` | **DONE** `de0c2ea` — multiplier 0.516→0.994, doctrines fire on principled conditions |

## What is DEPRECATED
Racing API as a data source (decommissioned 2026-05-14; **correction 2026-08-01: the
client file was NOT deleted — `app/data/racing_api_client.py` still exists.** Law 2 does
still hold in substance: the only importer is `archive/legacy/2026-05-19-cleanup/scripts/
run_live_analysis.py`, which is archived, so there is no live-path import. But "client
files deleted" was untrue, and a reader checking Law 2 by looking for the file's absence
would draw the wrong conclusion) · Sporting Life scraper (`scrape_results_sl.py`) · `velo_race_day_button.py` (do not use as authority) · `scrape_results_atr.py` (does not exist — any doc naming it is stale) · root `Makefile` (Benter v10.1 era) · root `cron.txt` (`/home/ubuntu` paths) · `COMMAND.json`.

## What is EXPERIMENTAL
International prerace arenas (`scripts/audit_international_*`) · HK/FR feature builders · Intent Layer V1 (patched, rerun required) · sqpe_v18 (NO_LIFT verdict, not wired) · Race Shape v1 (shadow only, form history parser live).

## In-Running Comment + Trainer Intent Tags (added 2026-07-10)
RP's per-horse in-running comment (e.g. "Made all, pushed along before 3 out,
ran on well") is now captured and classified — internal rule-based tagging
only, no external NLP/sentiment service.
- **Capture:** `parse_rp_results_capture.py` extracts each horse's sibling
  `.rp-horseTable__commentRow` from the raceday results HTML into
  `runner["in_running_comment"]`.
- **Persistence:** `ingest_results_to_horse_runs.py` (Step 13) writes it to
  Supabase `racing_horse_runs.in_running_comment` (migration
  `supabase/migrations/20260710_001_add_in_running_comment.sql`, applied
  2026-07-10; NULL for runs ingested before that date, not backfilled).
- **Classification:** `parse_runner_notes.py` (Step 13B) runs two independent
  tag families over RP text:
  - `FADE_PATTERNS` (existing) — why a horse ran badly: `BLED`, `LAME`,
    `HAMPERED`, etc., sourced from `comment_intel_score`/`nds_narrative` in
    the verdict JSON.
  - `TRAINER_INTENT_PATTERNS` (new) — why the yard ran it at all:
    `EDUCATIONAL_RUN`, `NEEDED_THE_RUN`, `EXPERIENCE_RUN`, `NOT_FULLY_TRIED`,
    `EASED_WHEN_BEATEN`, `CONNECTIONS_QUOTE_PRESENT` (flags any `(jockey
    said...)`/`(trainer said...)` aside for operator review regardless of
    keyword match) — sourced from the new `in_running_comment` field via
    `data/results/rp_results_YYYY_MM_DD.json`.
  Output: `data/runner_notes_YYYY_MM_DD.json`, `trainer_intent[]` array.
  Validated 2026-07-10 against 489 real comments: 14 `CONNECTIONS_QUOTE_PRESENT`
  hits, 0 false positives on ordinary running-line language.
- **Status:** `trust_policy: ARCHIVE_CONTEXT_ONLY_NOT_SCORING`,
  `velo_scoring_allowed: false` — shadow/context only, not wired into
  `HorsePassport` or live scoring yet.

## VFU Sign-Off Log
- **VFU-20 — OPERATOR SIGN-OFF GRANTED 2026-06-29:** Field-size remediation complete. 1,989 missing → 152 remaining (92.36% recovery accepted). 749 EW label changes accepted. EW profitability = `PARTIAL_EW_SIGNAL_NOT_PROFIT_PROOF` — no EW profitability claim authorised. No VP change, no model promotion, no Supabase write. VFU-21 NOT started — awaiting VCP-00 truth lock completion. Output: `data/reports/vfu_20_operator_brief.md`.
- **VFU-01 to VFU-12:** See `docs/current/VELO_VFU_TIMELINE_APPENDIX.md` (archived timeline).
- **VFU-13 to VFU-19:** COMPLETE — contamination catches (Kakirra=CONTAMINATED, MiK=PARTIAL), sigma master ledger, pattern tribunal. No pending operator gates.
- **DOCS-01 — ACCEPTED 2026-07-06** (operator ruling): PR #136 merged (`868dff3`). Agent wiki + system map spine live at `docs/current/`. Numbering ruling issued in the same decision: **VFU-13 is retired and must never be reused** — the next forensic mission is **VFU-22 — False-GREEN Feature Autopsy** (formerly proposed as VFU-13 before DOCS-01 index reconciliation).
- **VFU-22 — COMPLETE 2026-07-06:** PR #137 merged (`4f789b1`). 6 of 16 GREEN-gated days (37.5%) confirmed false-green across 31 available `sigma_results_*.json` dates. Class identified: `CONFIDENCE_FLOOD_FALSE_GREEN` (VP elevated broadly across the field without matching hit/miss discrimination — mean gap 0.039 vs 0.116 on true-green days; 2/6 false-green days show VP inverted, higher on losers than winners). Structural finding, not a fixable oversight — no VP Gatekeeper criteria change made. Output: `data/reports/vfu_22_false_green_feature_autopsy.md`.
- **VFU-23 — COMPLETE 2026-07-06:** PR #138 merged (`797cdef`). Confidence Flood Retrospective Diagnostic. Builds the thermometer, not the cure — a tested, reusable post-Sigma diagnostic (`scripts/ops/build_confidence_flood_diagnostic.py`, 21 tests pass) that reproduces the VFU-22 false-green set 6/6 with zero extras. Retrospective only; no pre-race gate change. See `docs/current/CONFIDENCE_FLOOD_DIAGNOSTIC.md`.
- **VFU-24 — COMPLETE 2026-07-06:** PR #139 merged (`ad1a4aa`). Confidence Flood Root-Cause Split. Splits the six confirmed false-green days into root-cause subtypes: 4 `GAP_COLLAPSE_FALSE_GREEN` (06-09, 06-16, 06-23, 06-30), 2 `HEALTHY_GAP_FALSE_GREEN` (06-18, 06-19) — both of which also carry `THRESHOLD_FLOOD_FALSE_GREEN` as a secondary subtype, explaining why they were false-green despite a healthy discrimination gap. Proposed no cure, no VP Gatekeeper change. See `docs/current/CONFIDENCE_FLOOD_ROOT_CAUSE_SPLIT.md`.
- **VFU-25 — COMPLETE 2026-07-07:** PR #140 merged (`92446ee`). Confidence Flood Cure Design Sandbox. Designed (did not implement) 5 candidate mitigations for the two VFU-24 variants: Gap-Collapse Guard, Threshold-Flood Guard, Green-Day Risk Overlay, Same-Day Post-Sigma Reporting Enhancement, Promotion/Rejection Criteria. All rated `DESIGN_ONLY`/`NEEDS_MORE_EVIDENCE`/`SHADOW_TEST_NEXT` — none left the sandbox. No cure implemented, no VP Gatekeeper change. See `docs/current/CONFIDENCE_FLOOD_CURE_DESIGN_SANDBOX.md`.
- **VFU-26 — IN PROGRESS (opened 2026-07-07):** Confidence Flood Evidence Expansion. Expanded the sigma_results corpus 31→42 dates (11 new, from this project's own sister worktree local artifacts). Reproduced the known 6-date false-green set exactly; found 4 new false-green dates; false-green rate held/increased (37.5%→43.5%); a new `WEAK`-gap-band `UNRESOLVED_FALSE_GREEN` case appeared, not fitting either VFU-24 primary subtype; Threshold-Flood Guard's measured false-positive rate rose from an unmeasurable 0/10 to a real 30.8% (4/13) with a larger true-green cohort. Verdict: `EVIDENCE_EXPANDED_MIXED_RESULT` — disease confirmed/strengthened, cure candidates not promoted (still `DESIGN_ONLY`/`NEEDS_MORE_EVIDENCE`/reporting-only `SHADOW_TEST_NEXT`). No cure implemented, no VP Gatekeeper change. Task contract `ops/task_contracts/VFU-26.json`, branch `vfu-26-confidence-flood-evidence-expansion`. See `docs/current/CONFIDENCE_FLOOD_EVIDENCE_EXPANSION.md`.

## VÉLØ Coherence Protocol (VCP) State (updated 2026-07-28)
- **VCP-00 — Truth Lock:** IN PROGRESS (2026-06-29). Stale root docs archived. CLAUDE.md rewritten as pointer-only. docs/current/ thinned to operational spine. ONE_TRUTH HEAD updated.
- **VCP-01 — Living State Packet:** COMPLETE (`ff86674`). `data/current/velo_living_state.json` (gitignored runtime state). Operator signed off 2026-06-29. Builder: `scripts/ops/build_velo_living_state.py`.
- **VCP-02 — Heartbeat V1:** COMPLETE (`5f83fec`). Reads living state only. 25 tests pass. Operator signed off 2026-06-29. Builder: `scripts/ops/build_velo_heartbeat.py`.
- **VCP-03 — Ten-Day Coherence Burn-In:** IN PROGRESS. 2/10 passing days (June 30 + July 1). Log stuck because `build_vcp03_burn_in_log.py` was never wired into the daily pipeline — **FIXED 2026-07-28**: now runs as Step 20B in `run_full_raceday_eod.py`. Days 3–28 (July 2–27) are permanently lost (heartbeat overwrites daily, no history kept). Count restarts from July 28. Log: `data/reports/vcp_03_burn_in_log.md`. Protocol: `docs/current/VCP_03_COHERENCE_BURN_IN_PROTOCOL.md`.
- **VCP-04 — Shadow Judgment:** NOT STARTED. Requires 10 passing burn-in days + operator sign-off.
- **Learning doctrine:** VÉLØ learns from every event. Only clean, verified events are allowed to train or promote predictive rules. Dirty events become failure-memory, not model-food. Three lanes: MEMORY_CAPTURE_OPEN (always) · FAILURE_LEARNING_OPEN (always) · PROMOTION_LEARNING_GATED (clean evidence only).

## Phase A–D Audit Corpus (added 2026-06-28)
- **Sigma local corpus:** `scripts/audit/build_sigma_local_corpus.py` → `data/training/sigma_local_corpus_latest.parquet` (1,050 rows, 36 dates, SR=26.7%). Run after any new sigma dates to extend.
- **Top gates (shadow/advisory only):** VP≥0.40+HIGH_CONF SR=54.2% (n=83) · VP+IMP≥0.4 SR=55.6% (n=36) · VP+MDS≥0.3 SR=52.8% (n=53) · RS≥1.5 SR=44.7% (n=38, now n=44/SR=38.6% as the corpus has grown — see verification note below)
- **RS≥1.5 gate — verified clean of the RPDC look-ahead leak (2026-07-27):** A real RPDC training-data leak was found and fixed the same day (`_fetch_horse_history`/`_trainer_stats` in `build_rpdc_daily.py` had no `run_date` cutoff, so backfilled/regenerated rows could leak a horse's own result into its own "history" — confirmed via `course_return_flag`: 87.9% win rate in contaminated data vs 16.7% in the genuinely clean same-day subset, base rate 13.0%). Traced whether this figure was affected: `build_sigma_local_corpus.py` reads `rpdc_release_score` only from immutable local verdict JSON snapshots (no Supabase, no live re-query — confirmed by reading its source). Pulled the exact dates behind every RS≥1.5-qualifying race (13 dates, 2026-06-12 to 2026-06-28) and cross-checked against all 40 historical `velo-prime-scoring` runs that scored later than their `source_date` (real rescore/backfill risk, from 266 total pipeline runs). **Zero overlap** — every RS≥1.5 qualifying race was scored same-day. This figure is genuinely clean, not an assumption.
- **Going code bug (A-3):** FIXED (`09f3252` + `8753b4f`). Both `paper_scorer.py` and `new_build_two_lane_score.py` now use -1 to 2 scale matching raceform_v17 training (Heavy=-1, Good=1, Firm=2). Median fallback corrected to 1.0. Regression tests in `tests/test_new_build_paper_scorer.py` (6 tests, all pass). Operator approved 2026-06-29.
- **RPDC missing tags:** STABLE_WARM / MARK_READY / MARK_NEAR / COURSE_RETURN absent from all May–Jun 2026 data. Investigate Supabase `runner_release_candidates`.
- **New scrapers/parsers:** `scripts/ops/scrape_bha_going_stick.py` (D-1, shell ready) · `scripts/ops/parse_runner_notes.py` (D-3, verdict intel only)

## Railway — What It Actually Does (2026-11-02 superseding the 2026-09-13 snapshot)

Railway runs the FastAPI dashboard plus scheduled RP capture, FormFav, and recovery-target
EOD services in project `sincere-empathy`, environment `production`. The dashboard service
is `velo-oracle` at https://velo-oracle-production.up.railway.app. The 2026-09-13 claim that
Railway ran only the dashboard is historical and must not be used for operations.

| Railway service | Status | Verdict |
|---|---|---|
| Dashboard (`app.main:app`) | **RUNNING since 2026-09-13** (was DOWN from at least 2026-08-08) | `/health` 200 healthy, sqpe_v17 loaded; `/api/canonical-scorecard?date=2026-09-11` = 1,415 rows; report-artifact routes answer `source=supabase_report_artifacts`. |
| Scoring cron | **ON RAILWAY** | `velo-rp-capture`, 07:00 UTC, authenticated RP HTML path. Local Windows remains fallback. |
| EOD/sigma chain | **RECOVERY TARGET ON RAILWAY** | `velo-results-sigma`, 21:00 UTC, `/railway.eod.toml`. Separate containers share no files; Supabase carries morning truth and report artifacts into EOD. Treat as active only after service config/deployment and a dated PASS/completed row are verified. |

**How the build really works (from the deployment manifest, not the files):** the service
builds from `/Dockerfile` (`python:3.11-slim`, `pip install -r requirements_production.txt`)
even though `railway.toml` says `NIXPACKS`; the service setting wins. The **start command is
`railway.toml` `[deploy] startCommand`** (deployment `configFile=/railway.toml`), which
overrides the Dockerfile `CMD`. `railway.json` is present but is not the config in use.

**Why it was down for five weeks — four stacked faults, all fixed 2026-09-13:**

| Fault | Symptom | Fix |
|---|---|---|
| `python-multipart` missing from `requirements_production.txt`; `/api/upload/spotlight` takes an `UploadFile` | app crashed on import | added (`45340bb`) |
| unpinned `scikit-learn` resolved 1.9.1, which cannot unpickle `sqpe_v17.pkl` ("No module named '_loss'") | `/health` 503, model CORRUPT | pinned `scikit-learn==1.8.0`, the version the live models load under (`45340bb`) |
| Railway executes `startCommand` in **exec form** (no shell), so `${PORT:-8080}` reached uvicorn literally — "is not a valid integer" | crash loop behind a **SUCCESS** deploy and a 502 | `startCommand = "sh -c 'uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}'"` (`e4acd06`) |
| Railway names the key **`SUPABASE_SERVICE_KEY`** (there is no `SUPABASE_SERVICE_ROLE_KEY`); the canonical fetch helper and `/api/dashboard-truth` read only ROLE_KEY or `SUPABASE_KEY` | canonical panels silently showed 0 rows | read `SUPABASE_SERVICE_KEY` too / `resolve_supabase_service_key()` (`8bb4eae`) |

**Rules that follow:**
- **Do not trust the GitHub deployment status for Railway** — it reported `failure` for deploys
  Railway itself marked SUCCESS, and SUCCESS itself only means the container started. Check:
  `railway deployment list --service velo-oracle`, `railway logs --service velo-oracle`
  (`--build` for the build), then `curl` the URL's `/health`.
- Any new Supabase read in the dashboard must use `resolve_supabase_service_key()`
  (`app/core/runtime_env.py`), never a hand-picked env var name.
- A start command that uses shell syntax must be wrapped in `sh -c`.
- **Readiness gate:** `[deploy] healthcheckPath = "/"`, `healthcheckTimeout = 300` (added
  2026-09-13). Railway keeps the old deployment serving until `/` answers, so a deploy no longer
  means ~2.5 min of 502, and a build that never starts is abandoned. Deliberately not `/health`:
  that returns 503 when the last scoring run is > 26 h old and would block every deploy after a
  missed race day. The old `[healthcheck]` table in `railway.toml` was never read by Railway.
- Reproduce production before pushing a deploy fix: fresh venv,
  `pip install -r requirements_production.txt`, start with only `SUPABASE_URL` and
  `SUPABASE_SERVICE_KEY` set. That surfaced the first two faults on 2026-09-13 and would
  surface the key-name one; only the exec-form fault needed Railway's runtime log.
- CLI login needs a pseudo-terminal: `script -qfc "railway login --browserless"`, then approve
  the printed link. The `RAILWAY_TOKEN` in `.env` is invalid (checked 2026-09-13).
- Non-fatal startup noise on Railway: `SECURITY VERIFICATION INCOMPLETE` (security validator
  cannot read `pg_class` through PostgREST) and the optional `shadow_verdicts` table missing.

**Operational verdict:** Railway is the intended independent daily executor. A green build
or container start is insufficient. Morning proof is date-specific race/verdict persistence;
EOD proof is complete RP results coverage, every mandatory EOD report step passing, and a
durable `pipeline_runs` PASS/completed row for `velo-results-sigma`.

## DEEP AUDIT 2026-08-01 — why work keeps needing 10 attempts

Operator question: why have so many agents executed badly here? Audited against code,
not docs. The answer is structural, and it is not mainly about agent competence: **this
system is built so that doing the right thing produces a false confirmation.**

### Cause 1 — success is unfalsifiable at the step level
- **49 orchestrator steps: 15 critical, 34 non-critical.** `run_full_raceday.py` has 28
  steps (11 critical / 17 non-critical); `run_full_raceday_eod.py` has 21 (4 / 17).
  A non-critical step failing cannot fail the day, by design — reasonable individually,
  but it means "the pipeline passed" carries almost no information.
  Counted by AST, not grep: walk each file for `ast.Call` nodes named `run` /
  `run_capture_stdout`. An earlier `grep -c "critical=True"` count published here was
  wrong (12/50) because grep counts text, not calls — see Cause 5.
- **12+ ops scripts print a `FAIL` status and still `exit 0`**, so the orchestrator's
  `critical=True` check can never catch them: `prove_supabase_persistence.py`,
  `parse_rp_results_capture.py`, `capture_proof.py`, `verify_hardening_state.py`,
  `side_effect_sentinel.py`, `task_contract_runner.py`,
  `velo_daily_run_truth_watchdog.py`, `check_rp_session_health.py`, and others.
  `build_rp_results_url_list.py` was in this class until `a70cbda`.
- **Nothing asserted counts until 2026-08-01.** Every single bug found this day was a
  count mismatch that no code compared: 1 URL vs 37 races · 0 predictions vs 49 verdicts
  · 1000 scorecard rows vs 1811 · 6 venues ingested vs 7 · 0 canonical learning events vs
  56 days of local files. Each was individually invisible and collectively fatal.

### Cause 2 — the instruments lie
`prove_supabase_persistence.py` (named by Law 6 as THE persistence check) reported
`supabase=0` for a day with 49 rows genuinely persisted (fixed 2026-08-02). The daily
truth watchdog had the same defect. `build_velo_living_state.py` read
`live_sentient_state_touched` from `sentient_state_shadow.json`, which has no such key,
so `.get()` always defaulted to `False` and its `compliant` verdict was incapable of ever
failing (fixed 2026-08-02 — it now reads the runner status file and reports `UNKNOWN`
when absent). When the verification tools are wrong, diligence does not save you;
checking harder returns the same false answer.

> **Correction 2026-08-02 to this section's first draft.** It originally claimed
> `live_sentient_state_touched` was "computed from the runner's own failure list rather
> than the live adapter's audit ... so that gate can never fire." That was too strong and
> partly wrong. The field IS derived from the runner, but legitimately: `run()` hashes
> `sentient_state.json` before the shadow adapters and again after, and raises
> `LIVE_STATE_TOUCHED` if it changed. It is a correctly-scoped guard against
> **unauthorized** mutation during the shadow phase, `False` is the right answer for it,
> and `eod_result_study_layer`'s `LIVE_STATE_MUTATION_DETECTED` check depends on it. The
> real defect was narrower: the runner published only the guard, and nothing reported the
> **authorized** live-adapter write that happens afterwards (operator sign-off
> 2026-07-26) — so `live_sentient_state_touched: false` read as "live state untouched
> tonight" when 49 engine updates had in fact been applied. Both facts are now published:
> `live_adapter_state_written`, `live_adapter_updates_applied`, `live_adapter_verdict`,
> `live_adapter_audit`, `shadow_adapter_*`, `live_state_write_authorized`, read from the
> adapters' own audit files. The guard is unchanged and still fails on unauthorized
> mutation. **Lesson: "this flag is lying" was itself a claim that needed the same
> count-and-verify discipline the rest of this section demands.**

### Cause 3 — this document asserted completion the code did not have
`ONE_TRUTH.md` opens with "IF THIS FILE CONFLICTS WITH ANY OTHER DOC, THIS FILE WINS."
Agents are therefore instructed to trust it. Three of its claims were false as of
2026-08-01 — "all 12 [generated_at scripts] are fixed", "app/main.py has every route",
"Racing API client files deleted" — all corrected above. An agent that trusted the first
one would never grep, and would leave the main sigma broken, which is precisely what
happened for a week.

### Cause 4 — near-identical names on non-identical things
`run_results_sigma.py` vs `run_multimodel_sigma.py`; `sentient_state.json` vs
`sentient_state_shadow.json`; `learning_gate` vs `learning_gate_status`; `NMK` vs
`NEWMARKET_JULY`; `data/reports/` vs `data/new_build/reports/`. Several of this day's
failures were a correct action aimed one identifier off target.

### Cause 5 — audits done with grep instead of a parser
Three wrong claims were published in this file on 2026-08-01 because they came from
`grep`, which matches text and cannot tell a function call from a comment or a string:
step counts (12/50, actually 11 and 34/49), a step list that silently omitted Step 9.1
(Radical Shadow), and a scheduler check that queried the one task name expected
(`VELO_Raceday_0700`) instead of enumerating all tasks — which is why a dead second
raceday task and a mis-pointed dashboard task went unseen for weeks.
**For anything structural — steps, routes, imports, call graphs — use a parser
(`ast`, `json`, `csv`), never grep. Enumerate; never query for what you expect to find.**

### The rule that follows
**Never accept a PASS as evidence. Require a count, and compare it to an independently
derived expected count.** Where that is impossible, say the number is unverified. This
applies to this document as much as to the code: every claim added here from now on
should carry the command that reproduces it.

### Open, not fixed (as of 2026-08-02)
| # | Issue | Evidence |
|---|---|---|
| 1 | ~~`check_rp_session_health.py` and `backfill_races_table.py` are not in git~~ **FIXED 2026-08-02 in `3f08322`.** Both are committed and pushed; a fresh clone no longer aborts with the false *"RP browser session is not logged in"*. | `git ls-files --error-unmatch` returns both |
| 2 | 2026-08-01 holds 555 midprice rows with NULL `horse_id` (written before the horse_id fix). Tonight's Step 20C/20D rebuild resolves 505 of them → new conflict keys → **INSERT not update**, leaving ~1,060 rows. | measured: 505/555 resolve against that date's racecard |
| 3 | Midprice horse_id resolution is **90%, not 100%** — 50 unresolved on 08-01 (Galway 30, Goodwood 7…), 1 each on 07-18 (`Aurelune`) and 07-25 (`Zarvali`). Root cause not investigated. | name in `midprice_shadow_{date}.json` matches no `horse_name` in `racecard_merged` |
| 4 | Runtime data artifacts are tracked in git. **The cleanup was attempted and did not take:** `.gitignore` already has rules for `data/reports/`, `data/new_build/`, `data/incoming_pdfs/`, `data/racecard_merged/` — but `git rm --cached` was never run, and git ignores `.gitignore` for files already tracked. **1,906 tracked files match an ignore rule** (`data/reports/` 1,114 · `data/new_build/` 327 · `data/incoming_pdfs/` 161 · `data/racecard_merged/` 68). `git status` therefore can never show whether **code** changed. **Do NOT blanket-untrack:** `data/new_build/` holds `horse_passports_v1.jsonl`, and git is that bank's only durable copy until Phase B gives it a Supabase table. | `git ls-files \| git check-ignore --stdin --no-index` — note `--no-index` is required, without it git skips tracked files and returns 0 |
| 5 | 2026-07-06 canonical: 1,647 scorecard rows but 324 learning events, 324 rows with `horse_id = ''` (empty string, not NULL — passes an `is.null` filter, fails a truthiness check). Pre-existing, untouched. | one-off `persist_july06_canonical_runtime.py` |
| 6 | **2026-05-14 is a hard identity seam.** Racing API decommission split the horse layer into two ID spaces that do not meet. `racing_horse_runs` is the only table that crossed it, by writing the new IDs into the same column: 91,125 rows `hrs_*` (to 2026-05-17) + 17,567 numeric `rp_uid` (from 2026-05-01). Every other horse table is `hrs_*`-keyed and frozen — `racing_horses` has **0 rows** with `last_seen ≥ 2026-05-14`; `horse_mark_profile` stopped 2026-04-14; `horse_bible` 2026-04-24; `horse_event_history` is empty. **The "183,699 horses in Supabase" are a dead archive in an ID space today's racecards cannot address.** | `horse_id like.hrs_*` vs `not.like.hrs*` counts; `rp_uid` join: `racing_horse_runs.horse_id` 139/256, `horse_profiles.id` 0/256 |
| 7 | `scripts/audit/pipeline_stale_run_audit.py` (committed 2026-06-08) **has never worked.** Line 58 selects `completed_at`, which does not exist on `pipeline_runs` (the column is `finished_at`) → HTTP 400 on every run. Then `stale_count` is `None`, so the `== 0` check fails, execution enters the "stale runs found" branch, and line 122 raises `KeyError: 'recovery_note'`. It also has no `load_dotenv()` and exits **0** on the missing-env path. Nothing calls it, so nobody found out. | run it: 400 → `KeyError`; `pipeline_runs` column list |
| 8 | **GitNexus `repo` by NAME resolves to the wrong index.** Two indexes share the name `velo-oracle-prime`. `repo:"velo-oracle-prime"` → 848 files (a 2026-03-24 index of `~/.openclaw/workspace/repos/`, commit `4bfb096`). `repo:"/mnt/c/Users/puror/velo-oracle-prime"` → 4,860 files (current). **Always pass the path.** Answers keyed on the name are five months stale and describe a different checkout — files it lists (`scripts/run_prime_today.py`, `scripts/backtest.py`) do not exist here. | `MATCH (f:File) RETURN count(f)` under each identifier |

## What is BLOCKED / KNOWN ISSUES (updated 2026-07-28)
- **Telegram scoring alerts:** DISABLED (`--no-notify`).
- **Railway:** dashboard only, running again since 2026-09-13 after five weeks down; scoring is not and cannot be on Railway (the two Windows tasks run it). See Railway section above.
- **Local test suite:** pytest 6.2.5 incompatible with pytest-asyncio 1.3.0; 3 test modules have import drift. **30/30 governance tests pass** (governance-v1-hardened tag @ `2cc135a`).
- **Learning gate:** Check daily — blocked on DEGRADED/UNKNOWN source or Council verdict not `PASS_TO_LEARNING`.
- **Calibration threshold:** `nightly_eod_learning_runner.py` classifies any VP > 0.35 loss as `CALIBRATION_ERROR` — too aggressive (catches ~57-85% of all losses). Fix: raise to VP > 0.55. Queued.
- **Gate enforcement:** 12 learning admission gate conditions (LEARNING_ADMISSION_GATE.md) are procedural only — none enforced in runner startup code. Runner auto-sets `learning_allowed=True`. Queued.
- **Council verdict not read by runner:** Runner writes `council_verdict = runner_verdict` in its own audit (line 389 `_finalize()`), never reads the actual Step 16b council output. Queued.
- **`_G_SHADOW_MODE`:** Playbook G multiplier computed every scoring run but never applied to VP. Env var `VELO_G_SHADOW_MODE` defaults to `shadow`. G has evolved over 3,466 races — most doctrines near 0.0 strength, aggression at floor 0.3. Before flipping to `live`: backtest shadow multipliers against sigma to verify lift. Queued after gate enforcement fix.
- **`build_rp_results_url_list.py`:** Requires a manifest in `racing_post_account_raw/live-full-racepages-YYYY-MM-DD*/`. If raw capture directory is absent, build the URL list directly from `racecard_injection.json` source_urls (replace `/racecards/` → `/results/`).

## What must happen BEFORE scoring
1. **Governed Task Runner mandatory:** All session commands must run via `python scripts/ops/governed_task_runner.py`.
2. Hardening log verification (`python scripts/ops/verify_hardening_state.py`) passes.
3. Branch protection readiness verification (`python scripts/ops/verify_branch_protection_readiness.py`) passes.
4. `worktree_safety_runner.py` (chained) passes.
5. `task_contract_runner.py` (chained) preflight passes.
6. `side_effect_sentinel.py` (chained) audit passes.
7. `python scripts/ops/velo_session_start_check.py` passes.
8. RP index + race pages captured; injection parsed; `validate_rp_injection.py` exits 0.
9. `build_racecard_merged_from_injection.py` and `build_rpdc_daily.py` run from the SAME injection path (`FINAL_CAPTURE_LABEL` chosen once at Step 4).
10. **No scoring until passport + RP PDF ingestion confirmed complete (added 2026-07-18).**
    `scripts/ops/check_scoring_readiness_gate.py` hard-wired into both `run_prime_today.py`
    (own entry point, unbypassable) and `run_full_raceday.py` (before Step 9). Checks New
    Build's passport feed exists (never overridable) and every GB/IRE venue has RP PDF
    fields merged into `racecard_merged` (USA/international auto-exempt via region field).
    Override PDF-only check with `--allow-missing-pdfs`. The four core models — Old VELO,
    New Build, No-RPR/SQPE Shadow, Champion Intent Shadow — are `critical=True` in
    `run_full_raceday.py`: a failure in any one fails the whole day, no silent partial pass.
    See THE_ONE_TRUTH.md HARD RULES #8-9 for full rationale.
11. **Passport COVERAGE is reported every day, warn-only (added 2026-08-02, `686488b`).**
    `check_passport_coverage()` in `check_scoring_readiness_gate.py`. Item 10's presence
    check passed every single day while real coverage sat at 45-63%, because the feed
    emits a row per runner whether or not a passport was found. On 2026-08-02: 116/256
    (45.3%), and 79 of the 140 missing held an official rating — they had raced.
    Judged on **GB/IRE only**, via the same per-race region data `_pdf_eligible_courses()`
    uses: blended, 64 international runners who structurally cannot have an RP passport
    drag the figure from 52.6% to 45.3%, and the warning could then never clear no matter
    how well Step 21 worked. Threshold 0.70, override `VELO_PASSPORT_COVERAGE_MIN`.
    **Warns, never blocks** — a degraded day must still score and still learn.
12. **RPDC input freshness — Gate 6 `HORSE_RUNS_STALENESS_WARN` (added 2026-08-02, `cccab84`).**
    `build_rpdc_daily.py` declares a dependency on `racing_horse_runs` being current.
    Gate 5 only measured staleness of `runner_release_candidates` — RPDC's own OUTPUT —
    and the two disagree: on 2026-08-02 output was 1 day stale (silent) while the input
    was missing 2026-08-01 entirely. Blast radius that morning: 2 of 256 runners had
    raced the previous day and were handed `days_since_run` 16 and 27 when the true value
    was 1; `campaign_run_no` and `runs_since_win` are wrong by the same mechanism.
    **The class matters more than the count** — on any day the EOD chain does not run, the
    next day's RPDC is silently wrong for every horse that ran on the missed day.
    A date counts as missing only when `runner_release_candidates` proves a card existed;
    otherwise it is reported as *unverifiable*. Warn-only, wrapped in try/except.
    Note `build_rpdc_for_date` **deletes the whole day before re-inserting** — back up
    before re-running.

## What must happen AFTER results (~21:00 BST) — Steps 10-20
```
Step 10A: python scripts/ops/build_rp_results_url_list.py --date YYYY-MM-DD --execute
Step 10B: python scripts/ops/racing_post_account_collector.py capture \
          --url-list data/racing_post_url_lists/rp_results_YYYY-MM-DD.txt \
          --date rp-results-YYYY-MM-DD \
          --profile-dir data/browser_profiles/racing_post_account_firefox \
          --execute --headed
          (--profile-dir is REQUIRED -- omitting it silently falls back to
          DEFAULT_PROFILE_DIR, an uninitialized/non-logged-in Chromium
          profile, and the browser crashes on launch. Root-caused 2026-07-10.)
Step 11:  python scripts/ops/parse_rp_results_capture.py \
          --date YYYY-MM-DD --capture-date rp-results-YYYY-MM-DD --execute
Step 12:  python scripts/ops/run_results_sigma.py --date YYYY-MM-DD --source cache
Step 12B: python scripts/ops/run_multimodel_sigma.py --date YYYY-MM-DD --execute
Step 13:  python scripts/ops/ingest_results_to_horse_runs.py --date YYYY-MM-DD
Step 13B: python scripts/ops/parse_runner_notes.py --date YYYY-MM-DD
          (TRAINER_INTENT tags from RP in-running comments -- see
          "In-Running Comment + Trainer Intent Tags" section below)
Step 14:  python scripts/ops/build_sigma_retrieval_corpus.py
Step 15:  python scripts/ops/update_mission_control.py --date YYYY-MM-DD
Step 16A: python scripts/audit/vp30_operator_card.py
Step 16B: python scripts/audit/run_velo_council.py --date YYYY-MM-DD
Step 17:  python scripts/ops/run_execution_bridge_shadow.py --date YYYY-MM-DD --mode SIM --audit-results
Step 18:  python scripts/ops/build_innovation_protocol.py --date YYYY-MM-DD
Step 19:  python scripts/ops/router_shadow_audit.py --prev-csv data/router_shadow_audit_latest.csv
Step 20:  python scripts/ops/nightly_eod_learning_runner.py --date YYYY-MM-DD
          (--date REQUIRED -- omitting it defaults to yesterday, which will
          FAIL if yesterday has no scored data. Root-caused 2026-07-10.)
Step 21:  PASSPORT BANK REFRESH (wired 2026-08-02, commit 686488b)
          21A build_rp_passport_bank_queue.py --batch-limit 500 --execute
          21B racing_post_account_collector.py capture --date passport-bank-YYYY-MM-DD
              --url-list data/racing_post_url_lists/passport_bank_next_batch_latest.txt
          21C parse_racing_post_account_capture.py --date passport-bank-YYYY-MM-DD --execute
          21D parse_rp_form_history.py --date passport-bank-YYYY-MM-DD
          21E new_build_horse_passports.py        (merge-in-place; NEVER --rebuild here,
              that drops every carry-over row and shrinks the bank to one night's scrape)
          All five are critical=False and run LAST, after learning has completed.
          Skip with --skip-passport-refresh. Skips loudly, never silently, when
          the queue is empty or the RP session is down.
Step 20F: persist_nightly_learning_events.py --date YYYY-MM-DD --execute
          (runner's jsonl -> velo_learning_events; wired 2026-09-13, non-critical)
Step 22:  persist_daily_artifacts.py --kind council --kind mission --kind ledger
          --kind reports --date YYYY-MM-DD --execute
          (cloud/--skip-passport-refresh path: date-scoped Council, Mission Control,
          model ledger and dashboard reports -> Supabase; never re-uploads the tracked
          historical passport bank). When passport refresh actually ran, Step 22 also
          adds --kind passports. Wired 2026-09-13; cloud scope hardened 2026-11-02.
```
Morning also runs `persist_daily_artifacts.py --kind reports` as its last step (2026-09-13).
`DAY COMPLETE` only when all pass plus final Council + Mission Control refresh.

**Run the orchestrators with `venv/bin/python`, never bare `python`** (corrected
2026-08-02). Steps are spawned with `sys.executable`, so the launching interpreter
is the one the capture steps get. The venv's Playwright bundles `firefox-1532`,
which owns the RP browser profile; the system python's bundles `firefox-1522`,
which refuses that profile with *"last used with a newer version of this
application"*. `check_rp_session_health.probe()` reports that as a plain `FAIL`,
so a wrong-interpreter launch is **indistinguishable from a logged-out session**.

**Note on Step 10A fallback:** If `build_rp_results_url_list.py` fails (no manifest), generate URL list directly from `racecard_injection.json` (replace `/racecards/` → `/results/`) and write to `data/racing_post_url_lists/rp_results_YYYY-MM-DD.txt`.

## What makes a day CLEAN vs DEGRADED
- **CLEAN:** observability `source_truth: RP_MERGED_CLEAN`, `flatline_count: 0`, `identity_failure_count: 0`, 100% races persisted.
- **DEGRADED:** >50% of runners missing `pdf_intel.postdata_score`/`or_compression_score` (`src/velo/source_truth_enforcer.py:98-117`). Scoring proceeds; learning is blocked.
- Mission Control derives `source_truth` from the latest observability packet (`UNKNOWN` when missing/malformed, never CLEAN by default) and blocks learning on DEGRADED/UNKNOWN. Tests: `tests/test_mission_control_source_truth.py`.

## What blocks learning (any one of)
Degraded/unknown source · Council **integrity** failure (`learning_disposition` = `INTEGRITY_BLOCKED` / `COUNCIL_RUN_MISSING` / `NO_AGENT_RESPONSES`) · pipeline truth other than `AUTOMATED_RUN_OK` or `MANUAL_RECOVERY_ONLY` · contaminated run IDs (`MC_CONFIG.CONTAMINATED_RUN_IDS`) · flatline/identity failures · Playbook G `live_sentient_state_touched != false`.

**Corrected 2026-09-13 — this list used to say any non-`PASS_TO_LEARNING` council verdict, and
`MANUAL_RECOVERY_ONLY`, block learning. Neither has been true since the 2026-08-02 operator ruling
("learning must happen every day, including degraded ones").** Both now block **promotion** only.
A `WATCH_ONLY` council blocks learning only when the reason is data trust, not strike rate
(`update_mission_control.py` → `_council_learning_disposition` → `src/velo/council/agents.py:61`).
Live proof: 2026-09-10 council `WATCH_ONLY` (SR 13.5%) → `learning_gate_status=OPEN`,
reasons `LEARNING_ALLOWED_DEGRADED_PERFORMANCE`, 38 learning events written; 2026-09-08 and
09-11 carry `GATE_PIPELINE_TRUTH_MANUAL_RECOVERY_ONLY` with learning `OPEN`.

## Global (FormFav) end-of-day sigma — SHADOW ONLY (added 2026-10-14)
The `velo-formfav-live` worker settles and reconciles every FormFav race day (US, CA, AU, HK, JP, FR, GB, IE) hourly once past 05:00 UTC, for the previous two UTC dates (`scripts/ops/formfav_global_eod.py`). Step 1 re-fetches results that are missing or not `final` (the live poller stops 180 min after the off). Step 2 writes one row per predicted race to **`formfav_sigma_audits`** (rollup view `formfav_sigma_daily`). Rows carry `basis`: `final`, `provisional` (provider still says interim but placings exist) or `no_result` — never blend them into one strike rate. It never writes `sigma_audits`, `velo_verdicts`, `pipeline_runs`, weights or Telegram, so international results do not feed UK learning. Manual run: `python scripts/ops/formfav_global_eod.py --date YYYY-MM-DD [--settle] [--dry-run]`. Disable with `FORMFAV_GLOBAL_EOD=0`.

## WORLD DAY — one place to see the whole world (added 2026-10-15)
**Two feeds, two jobs.** UK/IRE = Racing Post, local, scored by VELO (hard law 1 unchanged). Every other country = FormFav only, cloud, **shadow only**: it is stored, settled and reported, never scored, never staked, never written to `sigma_audits`.

| When | What | Where it runs | Output you can see |
|---|---|---|---|
| Continuous | World cards, form, predictions, results stored | `velo-formfav-live` (Railway) | `formfav_races`, `formfav_runner_form`, `formfav_predictions`, `formfav_results` |
| Before RP (Step 0) | FormFav stored and fresh? | `run_full_raceday.py` | stops the run if not (`--allow-partial-formfav` overrides) |
| Morning (Steps 1-9) | RP capture, FormFav enrichment (5.6, must reach 80%), VELO scoring | your machine | `velo_verdicts`, `formfav_uk_shadow_features` |
| Intraday | Results polled; picks and comparison live | worker + dashboard | WORLD DAY and VELO vs FORMFAV panels |
| End of day, world | Settle non-final results, then reconcile every prediction against its result, hourly from 05:00 UTC for the previous 2 days | `velo-formfav-live` | `formfav_sigma_audits` (final / provisional / no_result, never blended) |
| End of day, UK/IRE (Steps 10-20) | RP results, sigma, ingest, Mission Control, council, learning | your machine | `sigma_audits`, `velo_mission_control`, `velo_council_runs` |

**Where to look (all read-only):** dashboard `/dashboard` panels *WORLD DAY*, *VELO vs FORMFAV*, *FORMFAV FEATURE ENRICHMENT*; API `/api/world-day?date=`, `/api/velo-vs-formfav?date=`, `/api/formfav-shadow?date=`; Supabase views `world_day_status` (**one row per day, the end-of-day checklist for UK/IRE and the world**), `formfav_sigma_daily`, `formfav_sigma_edges` (where VELO/FormFav is winning, with a sample-size flag), `formfav_race_picks` (FormFav's own top 3 per race, not VELO selections), `velo_vs_formfav`. Container mirror of each world sigma: `data/sigma_results/formfav_global_sigma_YYYY_MM_DD.json`.

**A day is complete when:** `world_day_status` shows `world_eod_rows = world_predicted`, `uk_sigma_missing = 0`, and Mission Control `learning_gate_status = OPEN`. Anything else is `DAY INCOMPLETE` and names the gap.

**Did FormFav affect VELO's decisions?** No. Prime's scoring code never references it, and `select count(*) from velo_verdicts where full_analysis::text ilike '%formfav%'` returns 0 (checked for the 39 verdicts of 2026-10-14). It stays that way until a lane wins the chronological ablation in `docs/engineering/FORMFAV_UK_ENHANCED_VELO_PLAN_V1.md`.

**Race-day order, FormFav first (added 2026-10-15):** `run_full_raceday.py` Step 0 runs `scripts/ops/formfav_readiness.py` (FormFav stored and fresh for the day) before the RP capture; Step 5.6 then enriches from those stored rows and must cover >=80% of GB/IE races before Step 9 scores. `--allow-partial-formfav` overrides both. Analysis of how RP and FormFav differ and how each is fed: `docs/engineering/RP_VS_FORMFAV_DATA_FLOW_V1.md`.

### FormFav enrichment reads the worker's stored data (added 2026-10-14)
The UK/IRE shadow job (`run_formfav_uk_enhanced_shadow.py`) used to re-call FormFav's API and failed closed with **zero** enrichment on 2026-10-13 and 10-14 (HTTP 429 on `/meetings`: one rate-limited key shared with the live worker). It now uses `src/velo/formfav_cache_client.py`: meetings, race form and predictions come from `formfav_races` / `formfav_runner_form` / `formfav_predictions` (written by `velo-formfav-live`), falling back to the live API only on a miss or rows older than 12 h. Prices and track bias are not cached. Opt out with `FORMFAV_ENRICH_FROM_CACHE=0`. **Step 5.6 now fails closed unless FormFav enriched >=80% of in-scope GB/IE races** (`--min-coverage`, env `FORMFAV_MIN_COVERAGE`; exit 3, status `SHADOW_PARTIAL_ENRICHMENT`), so scoring (Step 9) cannot start on a thin FormFav day; `run_full_raceday.py --allow-partial-formfav` is the explicit override. The unattended cloud cron (`--source supabase`) now exits 0 with `WAITING_FOR_RP_CARDS` when RP cards are not archived yet, instead of crashing. Race-level `/form` fields now live in `formfav_races.form_meta` (the per-tick `metadata` rewrite used to erase them). Still shadow only: nothing here changes Prime scoring.

**See what FormFav predicts next to VELO:** `select * from velo_vs_formfav where race_date = current_date;` — per GB/IE race: both top picks, whether they agree, FormFav's probability and rank for VELO's pick (and VELO's for FormFav's), and the winner / who was right once results are in. Read-only.

## Next safe command
```
python scripts/ops/velo_session_start_check.py
```

## NEVER touch without operator approval
Live weights/profile in `velo_prime_ensemble.py` · `models/sqpe_v17/` and `models/specialist/` · `app/agents/betfair_execution_agent.py` + `betfair_trading_agents.py` (never import into live path) · LIVE guard in `src/velo/execution_bridge.py` · `data/sentient_state.json` · Sigma Telegram format (LOCKED) · old verdicts in Supabase · `MC_CONFIG.CONTAMINATED_RUN_IDS`.
