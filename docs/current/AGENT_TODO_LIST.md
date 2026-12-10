# VÉLØ Agent To-Do List

> **Scope:** the queue of concrete missions any agent (Claude or otherwise)
> can pick up next. Each mission has a scope, acceptance criteria, the
> governance gate it respects, and the evidence it must leave.
> **Law:** nothing on this list may be classified "done" without an entry
> in `docs/current/DIARY.md` **and** an updated row in
> `docs/current/INTELLIGENCE_COMPONENT_REGISTER.md`. The register's rules
> on evidence apply to every status move.

**Authored:** 2026-11-29 after the operator's PR #237 assessment. The
priorities (P0–P3) and Pass 4 are the operator's — this file formalises
them. If the assessment contradicts this file, the assessment wins.

---

## How to use this list

1. Pick the lowest-numbered P row that is still OPEN.
2. Open a branch named like the mission (`feat/narrative-shadow-02`,
   `fix/doctrine-ledger-revive`, `audit/learning-gate-enforcement`).
3. Follow the "Scope" exactly — no scope creep, no incidental cleanups.
4. Deliver the "Acceptance" evidence.
5. Diary entry on top of `docs/current/DIARY.md`, defect row updated in
   the table if one applies, register row updated in
   `INTELLIGENCE_COMPONENT_REGISTER.md`.
6. Open the PR. Label it with the mission id.
7. **Do NOT** change a scoring field, model weight, ensemble blend, or
   Supabase table outside the mission's declared scope. Hard Laws apply
   on every mission without exception.

---

## P0 — Governance repair (do these before any new learning fires)

### P0.1 — AUDIT-LEARNING-GATE-01
- **Status:** OPEN.
- **Why:** The operator's assessment flags "`learning_gate.py` exists but
  reportedly has no callers. The runner hardcodes `learning_allowed=True`."
  The register's R-3 confirms. Before any automated promotion fires, we
  need the gate wired or the hardcode explained.
- **Scope:**
  1. Grep every importer of `app/ml/learning_gate.py` across the live
     path, scripts, and runners.
  2. Confirm the runner hardcodes `learning_allowed=True`
     (`run_full_raceday_eod.py` Step 20B after Fix 1).
  3. Write `docs/current/LEARNING_GATE_AUDIT.md` with the evidence.
- **Acceptance:** the audit doc exists with file:line citations for every
  check. **Not a code change.** The fix follows in P0.2.
- **Governance:** LAG. **NO_LIVE_SCORING_CHANGE.**

### P0.2 — WIRE-LEARNING-GATE-02
- **Status:** OPEN (blocked by P0.1).
- **Scope:** Call `app/ml/learning_gate.py` inside `run_full_raceday_eod`
  Step 20B before any doctrine update. Refuse to promote if any of the
  12 LAG conditions fail. Log the refusal reason to
  `pipeline_runs.error_message` and `canonical_learning_events`.
- **Acceptance:** at least one test that forces a LAG condition to fail
  and asserts `learning_allowed=False` is propagated end-to-end;
  diary entry proves it ran in a shadow mode first; register R-3 moved
  to CLOSED.
- **Governance:** LAG. **NO_MODEL_PROMOTION** until a shadow run passes.

### P0.3 — DOCTRINE-LEDGER-REVIVE-03
- **Status:** OPEN.
- **Why:** R-5. `velo_doctrine_registry` has 10 rows ever, dead since
  2026-04-22. Playbook G evolves live but its history is not recorded.
  Every strength change must be rowed and be reversible.
- **Scope:**
  1. Reconstruct what evidence we have for the April → November period.
     Playbook G state files + git history are the two sources.
  2. Write a backfill script that upserts one `velo_doctrine_registry`
     row per detected strength change with the commit sha that caused
     it. If a change has no detectable cause, mark its `source` as
     `UNDETERMINED` and log a count.
  3. Wire the Playbook G live adapter to write a new row on every
     strength change going forward.
- **Acceptance:** `select count(*) from velo_doctrine_registry` ≥ the
  count of distinct strength values ever observed in the state file,
  minus allowed noise; diary names how many `UNDETERMINED` rows; R-5
  CLOSED.
- **Governance:** HL3. **NO_MODEL_PROMOTION.** Writes only to the ledger.

### P0.4 — APRIL-22-SILENT-FAILURE-FORENSICS-04
- **Status:** OPEN.
- **Why:** R-6. Three shadow tables stopped writing on 2026-04-22:
  `velo_shadow_results`, `velo_shadow_rank_movement`, `shadow_audit_log`.
  The operator wants the deploy responsible identified and the missing
  intelligence quantified.
- **Scope:**
  1. `git log` all merges on `main` between 2026-04-20 and 2026-04-24.
  2. For each, run `grep -r 'shadow_results\|shadow_audit\|shadow_rank_movement'`
     against the before/after trees. The deploy that removed the writer
     will drop callers.
  3. Write `docs/current/APRIL_22_SHADOW_POSTMORTEM.md` with the deploy
     SHA, the lines removed, and the per-table row-count estimate of what
     we would have captured since.
  4. Recommend one of three outcomes: REVIVE (rewrite the writer),
     DELETE (drop the three tables in a schema sweep), or ARCHIVE (leave
     and document).
- **Acceptance:** postmortem doc exists with the evidence. The operator
  picks one of the three outcomes. R-6 CLOSED once that outcome is
  implemented in a follow-up mission.
- **Governance:** OPS. **NO_LIVE_SCORING_CHANGE.**

---

## P1 — Behavioural stack wiring (same pattern as MANIP-SHADOW-01)

### P1.1 — NARRATIVE-SHADOW-02 — **IN REVIEW (this PR)**
- Wires `app/intelligence/narrative_disruption.py` as a shadow;
  table `narrative_disruption_shadow`; see PR branch
  `feat/wire-narrative-disruption-shadow`.
- **Acceptance when merged:** 500 rows across 2–3 weeks will be
  enough to measure whether a flagged `contrarian_opportunity` predicts
  anything against Sigma. Diary entry closes this P1 and opens the next.

### P1.2 — VERIFY-MANIP-SHADOW-01 POST-FIRST-RUN
- **Status:** OPEN (blocked by tomorrow's 07:00 run).
- **Scope:** After the next scoring run lands, confirm
  `market_manipulation_shadow` was written. Run:
  ```sql
  select run_date, count(*), sum(case when flag then 1 else 0 end) as flagged
  from market_manipulation_shadow group by run_date order by run_date desc;
  ```
  Diary the counts and the first pattern distribution. Any write failure
  means a bug — do not ignore.
- **Acceptance:** at least one run_date with >0 rows; diary names the
  pattern mix.
- **Governance:** AUT.

### P1.3 — COGNITIVE-TRAP-SHADOW-03
- **Status:** OPEN.
- **Scope:** Mirror the narrative-shadow pattern for
  `app/ml/cognitive_trap_firewall.py`. New table
  `cognitive_trap_shadow`. Wire into
  `score_race_velo_prime` after the narrative block.
  Read the firewall's current interface first — the wrapper may have to
  provide fake features.
- **Acceptance:** 12+ tests; `cognitive_trap_shadow` migration applied;
  diary entry; register row added.
- **Governance:** LAG. **NO_LIVE_SCORING_CHANGE.**

### P1.4 — CONFIDENCE-GOVERNOR-SHADOW-04
- **Status:** OPEN.
- **Why:** The operator's assessment wants to investigate it; this is
  the next behavioural module after cognitive trap.
- **Scope:** Mirror the pattern. Shadow table
  `confidence_governor_shadow` with `would_publish` boolean +
  `publish_block_reason` text + observed VP. Measure how many
  high-VP verdicts the governor would have blocked; if it catches
  losing verdicts at scale, promote to a hard pre-publication gate
  under a separate PR with operator gate.
- **Acceptance:** same pattern; diary; register row.
- **Governance:** LAG → HL3 if promoted to a gate.

### P1.5 — UNCOMMENT-TRACK-CONTEXT-05
- **Status:** OPEN.
- **Why:** R-2. `track_context.py` now exists but the import in
  `velo_prime_service.py:36` remains commented.
- **Scope:** First, `git log` the commit that commented it out and read
  the diary entry explaining why. If no reason survives, add the import
  under env flag `VELO_TRACK_CONTEXT_ENABLED` (default off), then observe
  on three live runs before flipping the default on. **Do NOT uncomment
  the import without reading the history first.**
- **Acceptance:** diary cites the history lookup; flag added; three
  observed runs documented; R-2 CLOSED.
- **Governance:** HL3. Flag-only until observed.

### P1.6 — FORMFAV-HEAD-TO-HEAD-WEEKLY-06
- **Status:** OPEN.
- **Why:** R-8. The H2H shadow runs only on manual dispatch; last 2026-11-15.
- **Scope:** Add a scheduled `workflow_dispatch` input to
  `score-daily.yml` for `job: formfav_h2h`, or a weekly Railway cron.
  The runner is `scripts/research/formfav_head_to_head.py`.
- **Acceptance:** one real weekly run completes with a report file in
  `data/reports/`; R-8 CLOSED.
- **Governance:** OPS.

---

## P2 — Evidence and health

### P2.1 — SPECIALIST-BRIER-90D-07
- **Status:** OPEN.
- **Scope:** For each specialist in `models/specialist/*` and the
  rich-context challenger, pull the last 90 days of predictions
  against settled outcomes (`canonical_model_scorecards` ↔
  `canonical_learning_events`), compute Brier, log-loss, calibration
  slope, rank-1 and top-3 accuracy. Write
  `docs/current/SPECIALIST_PERFORMANCE_90D.md`.
- **Acceptance:** the doc exists with one table per specialist; register
  §3.3 Contribution column filled with real numbers; NOT_MEASURED rows
  removed.
- **Governance:** HL3 read-only — no promotion follows automatically.

### P2.2 — PASS-2-GITNEXUS-VERIFY-08
- **Status:** OPEN.
- **Scope:** For every row in `INTELLIGENCE_COMPONENT_REGISTER.md`
  marked DISCONNECTED, run `gitnexus_impact {direction: "upstream"}`.
  Any row where a live caller is actually found gets promoted (LIVE or
  DEGRADED) with the caller cited in the Reads column.
- **Acceptance:** PR amending the register with the verified classes;
  diary entry names how many rows moved.
- **Governance:** docs-only.

### P2.3 — PASS-3-SPECIALIST-TRAINING-SUMMARY-READ-09
- **Status:** OPEN.
- **Scope:** Each `models/specialist/*/` and `models/sqpe_v17/`
  directory has a `training_summary*.json`. Extract reported Brier /
  log-loss / class distribution at training time. Document them under
  `docs/current/SPECIALIST_TRAINING_SUMMARY.md`, cross-reference with
  P2.1's live numbers to spot drift.
- **Governance:** docs-only.

### P2.4 — DEAD-WRITER-SHADOW-TABLE-SWEEP-10
- **Status:** OPEN (blocked by P0.4's outcome choice).
- **Scope:** Execute one of REVIVE / DELETE / ARCHIVE per P0.4's
  recommendation for `velo_shadow_results`, `velo_shadow_rank_movement`,
  `shadow_audit_log`.
- **Governance:** OPS. Schema migration required.

### P2.5 — DELETE-OR-GATE-CONTINUOUS-RETRAINING-11
- **Status:** OPEN.
- **Why:** R-4. `app/governance/continuous_retraining.py` exists and is
  DISCONNECTED. If it ever ran it would violate Hard Law 3.
- **Scope:** Either delete the file entirely, or wrap every entrypoint
  in `assert os.getenv('VELO_OPERATOR_RETRAIN_GATE') == '<operator sha>'`
  that cannot be true in Railway. Diary which was chosen and why.
- **Acceptance:** `grep -r 'continuous_retraining' app/ src/ scripts/`
  returns zero hits outside the gated entrypoint or the file no longer
  exists; R-4 CLOSED.
- **Governance:** HL3.

### P2.6 — SQPE-V18-SHADOW-LOAD-12
- **Status:** OPEN.
- **Why:** R-9. `models/sqpe_v18/` exists but is never loaded.
- **Scope:** Load v18 beside v17 into the shadow lane; write a single
  column `sqpe_v18_shadow_prob` on `canonical_model_scorecards` through
  a side-table, not the scorecard itself; compare Brier/log-loss over
  90 days. Promotion to replace v17 is operator-gate only.
- **Governance:** HL3. **NO_MODEL_PROMOTION.**

---

## P3 — Platform and discovery

### P3.1 — REGISTER-AUTO-ENFORCEMENT-13 (Pass 4)
- **Status:** OPEN. **Operator-added priority** in the PR #237
  assessment: "introduce automated checks that detect when a component
  loses its downstream consumer, stops producing records, becomes
  degraded or operates without its required governance gate."
- **Scope:**
  1. Write `scripts/ops/register_auto_enforcement.py` — reads the
     register, queries Supabase for every component with a declared
     last-write table, and emits a report of drift (anything newly
     silent, anything writing without a governance gate row).
  2. Add it to `score-daily.yml` as a nightly `workflow_dispatch` job
     and a Railway weekly cron.
  3. On a drift hit, write a row to a new `register_drift_alerts`
     table and surface in the World dashboard.
- **Acceptance:** the register becomes self-enforcing; one real drift
  hit is caught in the first week of operation (test on past data).
  Register §9 "How to amend" gets a new rule: *"Drift alerts override
  stale register rows."*
- **Governance:** OPS.

### P3.2 — RAW-RAG-MEMORY-BENCHMARK-14
- **Status:** OPEN.
- **Why:** Operator's handover document lists RAW-RAG as a core
  integration. Benchmark whether retrieval against our RP/PDF/passport
  corpus adds anything over the current ensemble before any product
  work builds on it.
- **Scope:** Shadow only. Build the index, score a 90-day holdout, write
  a doc.
- **Governance:** HL3 read-only.

### P3.3 — PINO-INSPIRED-BRAIN-VIZ-15
- **Status:** OPEN.
- **Why:** PR #237 assessment: the register should power an interactive
  brain visualisation inside VÉLØ WORLD showing LIVE / SHADOW /
  DISCONNECTED paths.
- **Scope:** Prototype a read-only view that renders the register as a
  graph (nodes colour-coded by status, edges from Reads/Writes columns).
  Operator view shows execution paths + missing connections.
- **Governance:** docs/UI only.

### P3.4 — GENESIS-16
- **Status:** OPEN. Long-horizon.
- **Why:** Operator's handover lists Genesis — a controlled, auditable
  improvement loop. Cannot be scoped until P0 governance is restored.

### P3.5 — PHONEBOX-17
- **Status:** OPEN. Long-horizon.
- **Why:** Operator wants a physical monitoring and command interface.
  Cannot be scoped until P3.1 lands (there has to be something to show).

---

## Mission template (copy when adding a new row)

```
### P?.? — MISSION-ID
- **Status:** OPEN / IN PROGRESS / DONE.
- **Why:** 1 sentence, cite the register or a diary defect.
- **Scope:** 1–4 bullets. No scope creep.
- **Acceptance:** what evidence proves it is done.
- **Governance:** HL3 / HL2 / LAG / STE / OPS / AUT / NONE.
```

---

## What this list does NOT include

- Any mission that changes live model weights outside the explicit
  operator gate.
- Any mission that enables live staking (Hard Law 2).
- Any mission that replaces the RP HTML source with the decommissioned
  Racing API (Hard Law 1).
- Routine scoring-day operations (owned by the Steps 1-20 in
  `THE_ONE_TRUTH.md`).
- Research backlog items that have not been operator-approved. Those
  belong in `docs/current/RESEARCH_BACKLOG.md` (not yet created).

ONE TRUTH. NO ORPHANED INTELLIGENCE. NO UNVERIFIED LEARNING.
