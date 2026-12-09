# TASK.md — 2026-12-09

Three jobs, in order. Status as of 2026-12-09 12:45 UTC, verified against git and Supabase.

---

## 1. Commit the tier-X fix — ✅ DONE (committed + pushed)

`scripts/ops/run_results_sigma.py`: tier-X (abstention) races legitimately produce no
`sigma_audits` row, but `_sigma_persistence_complete()` assumed one row per matched
race — guaranteeing a false `SIGMA_AUDIT_PERSISTENCE_INCOMPLETE` FAIL on any card
with a tier-X race (observed Dec 5, 6, 8).

- Fix: `expected_rows` override in `_sigma_persistence_complete()`, wired through
  `_close_sigma_run()`; `sigma_blocked_x` counted in STEP 6; hard-fail alert taught
  the same exclusion.
- Contract test updated to the new close signature + 6 new cases (excluded rows →
  PASS; real shortfalls → FAIL). **64 sigma-related tests green.**
- **Committed `a648d17a` and pushed to origin/main ~12:10 UTC** (explicit GO in the
  task brief). Confirmed on GitHub via `git ls-remote`.

**Remaining (verification, not work):** tonight's 2026-12-09 21:00 UTC EOD is the
live proof — the card carries exactly 2 tier-X races (932954, 932960, verified in
`velo_verdicts`). `pipeline_runs` `velo-results-sigma` row = PASS with the exclusion
disclosed → fix proven in production. Old error code again → the Railway deploy did
not happen (no RAILWAY_TOKEN to verify the deploy from the repo).

---

## 2. Continue `run_prime_today.py` decomposition — ✅ DONE (to diminishing returns)

The prior brief was stale: steps 4–7 were **already extracted** before this session
(`stage_step4_persist`, `stage_step5_telegram`, `stage_step6_backup`,
`stage_step7_exit`). The last genuinely inline chunk was the 40-line `__main__`
unhandled-exception observability harness.

- Extracted as **S33 `scripts/ops/stages/stage_unhandled_exception.py`**
  (`report_unhandled_exception`), verbatim behaviour: observability packet
  (best-effort, uncontrolled path) + active `pipeline_runs` row closed as FAIL +
  re-raise. 3 new unit tests.
- `run_prime_today.py`: **499 → 460 lines**. Everything left in `main()` is
  stage-call glue.
- Side repair: `tests/test_sigma_28b_run_prime_today_flags.py` — a contract test
  that had been failing since MAIN-01+02 moved the `_write_runner_snapshots` call
  into `stage_step6_backup` (it inspected the old module). Now checks the owning
  module and matches the writer under either binding name. 7/7 green.

Committed in `6a6ffb60` (see note below).

---

## 3. Fix the Horse-History wrapper bug — ✅ DONE (root-caused, fixed, verified; full-OK e2e pending a healthy Supabase window)

**The reported bug** — the raceday step reported `rc=0` (green) while Supabase
showed `status: FAILED`: the shadow lane is fail-soft by contract (exit 0), and
`run_full_raceday.run()` counted only the return code. **The lane had FAILED every
morning Dec 4–9 while the day summary showed a clean PASS.**

**Deeper root cause (why the lane failed):** `fetch_history` sent 40-name
`OR(horse.ilike…*)` queries to `raceform`; Supabase 500s on ~7+ OR branches
(statement timeout ~8.3s, ~1.4s/branch, **load-dependent** — measured 2026-12-09
12:00–12:37: 6 names OK, 4 names 500, even 1 name 500 during a spike, recovered
12:20).

**A third bug found in passing:** `write_shadow_rows` popped the `detail` field off
the `__run__` status row before the POST (the error message never reached
Supabase) — and the table has **no `detail` column**, so naively sending it would
400 the whole write (proven live: `WRITE_FAILED`).

**Fixes (all in `6a6ffb60`):**
- `run_full_raceday.run()` gains `status_probe`: reads the lane's dated JSON
  artifact (only if written during this step — mtime check), and any status other
  than OK/PASS flips the step to a disclosed `FAIL(non-critical) [FAILED]` with the
  error detail on the console. The day continues (non-critical), but **rc=0 no
  longer means green**. Day summary shows the lane status.
- `fetch_history`: batch 40 → 4, 4-way parallel (516-horse card ~14 min → ~4 min),
  **adaptive halving** on any 500 down to single names (never observed failing),
  3× retry with 5/10/15s backoff, 720s global deadline
  (`HH_FETCH_DEADLINE_SECONDS`) so the lane can never eat the 900s step budget.
  Partial history ⇒ whole lane FAILs (abstain > mis-score: a horse with real
  history must never be scored as a debutant).
- `write_shadow_rows` **feature-detects** the `detail` column via the PostgREST
  OpenAPI spec and only sends it when the column exists.
  **Operator action:** `ALTER TABLE horse_history_shadow ADD COLUMN detail text;`
- `tests/test_horse_history_shadow_honesty.py`: 11 cases (probe staleness,
  rc-0-with-FAILED honesty, NO_RUNNERS disclosure, detail round-trip,
  no-column regression). All green.

**Verification state:** every failure mode verified live on the 2026-12-09 card
(halving, named-horse retry exhaustion, deadline, status-row `WRITTEN` even on
FAILED, wrapper console disclosure demoed). A **full-OK e2e is pending** a healthy
Supabase window — the next morning run (2026-12-10 ~07:00 UTC) is the natural
recovery; a manual re-run in a healthy window also works (idempotent upsert).

---

## Commit record (both on origin/main, confirmed via `git ls-remote`)

| SHA | Content | Pushed by |
|-----|---------|-----------|
| `a648d17a` | Job 1 — tier-X gate fix + contract tests | this session (VELORIUM), ~12:10 UTC |
| `6a6ffb60` | Jobs 2 + 3 — wrapper honesty, robust fetch, S33, stale-test repair | **a parallel agent session at 12:35:21 UTC** (Co-Authored-By: Claude Sonnet 4.6); contents verified line-by-line identical to this session's final code; working tree has zero source drift vs origin/main |

## Actions — self-served vs. operator-only (updated 12:50 UTC)

### Self-served (background processes launched from this session, best-effort —
### they die if the machine sleeps before their trigger time)

- **EOD watcher (PID 49591)** — at 21:10 UTC tonight: polls `pipeline_runs` for the
  `velo-results-sigma` row (up to 21:40), writes the verdict to
  `data/reports/eod_tierx_verification_2026-12-09.json` and to Supabase
  (episode + knowledge row 1). Job 1's live proof will be recorded without
  operator action.
- **Shadow-lane retry (PID 49932)** — at 10:00 UTC 2026-12-10: if the morning
  run's lane attempt for 2026-12-10 is missing or FAILED, re-runs the lane once
  (idempotent) and records morning+retry outcomes to
  `data/reports/shadow_lane_retry_2026_12_10.json` and a Supabase episode.

### Operator-only (genuinely not possible from this shell)

1. `ALTER TABLE horse_history_shadow ADD COLUMN detail text;` — the Supabase
   `sql()` RPC is **not exposed** (404 verified), so DDL cannot be run over REST.
2. ~~Railway credentials~~ — **RESOLVED 2026-12-09 ~14:50 UTC.** The supplied
   token is a WORKSPACE token; it belongs in `RAILWAY_API_TOKEN` (not
   `RAILWAY_TOKEN`, which is project-token-only — founder-confirmed). Stored in
   gitignored `.env` as `RAILWAY_API_TOKEN` + `RAILWAY_PROJECT_ID`. Verified:
   real API is backboard.railway.com/graphql/v2; `railway status` works;
   project/sincere-empathy has 14 services; latest deployments for
   velo-results-sigma, velo-prime-scoring and velo-oracle are all
   **SUCCESS @ fe52ffd2** (main HEAD, deployed 12:50:22Z); sigma
   `nextCronRunAt = 2026-12-09T21:00:00.000Z`. `railway list` cannot work
   with a workspace token (account-scoped `me` query) — expected limitation;
   direct GraphQL covers it.
3. **LLM Morning Brief is dead on BOTH environments.** Corrected 12:47 UTC after a
   real inference test: `POST /chat/completions` with the local `DEEPSEEK_API_KEY`
   returns 401 **"User not found"** — the OpenRouter account behind these keys no
   longer exists. (The earlier "200" checks hit `/api/v1/models`, which is public
   and does not validate the key — false positive, corrected.) Action: create new
   OpenRouter (or DeepSeek-native) keys and set them in both local `.env`
   (`DEEPSEEK_API_KEY`) and the Railway velo-prime-scoring environment.
