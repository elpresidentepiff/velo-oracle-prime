# Official Handicap Ledger v1

**Contract ID:** `FUNDAMENTAL-PRICE-240`
**Status:** shadow evidence only; not a Prime feature or decision policy

## Purpose

The Official Handicap Ledger is a canonical, append-only record of the factual
handicap conditions known before a race starts. It gives the later Fundamental
Core a stable source for questions such as whether a runner is above or below a
declared rating band, how much weight it carries relative to the top weight,
and which official facts were actually available at scoring time.

It is deliberately an evidence layer. It must not alter Prime, rank runners,
produce a bet, consume provider predictions, or rewrite an immutable pre-off
packet.

## Source and time-safety contract

Rows are built only from the existing canonical normalised racecard facts used
by the governed race-day pipeline. The runner source capture timestamp and
race off-time are preserved. A row is marked `captured_pre_off` only when both
timestamps are present and the source capture occurred strictly before off
time.

The contract does not infer missing facts. In particular, weight-for-age,
jockey allowance and penalties are persisted only when the upstream canonical
racecard provides an explicit factual value. Absent values remain `NULL`, the
row is `PARTIAL`, and the missing fields are listed in `missing_fields`.

No FormFav probability, provider ranking, provider selection, provider
confidence, market price, result, or post-race data is stored by this ledger.

## Stored evidence

Each append-only runner row contains:

- canonical race/runner identity, race date and source provenance;
- capture/off timestamps plus pre-off truth status;
- official rating and any declared rating band;
- carried/top weight, pounds from top weight, and whether the runner is
  outside the declared handicap band;
- explicitly supplied weight-for-age, jockey claim and penalty values;
- factual race context: class, type, course, distance, going, surface and
  field size;
- field coverage flags, a complete/partial status, missing-fact names and a
  deterministic input hash.

Daily coverage reports have the declared contract
`official_handicap_ledger_report_v1`. They record the number of rows,
complete/partial counts, `pre_off_safe_count`, factual coverage counts for
**every** declared field (including `0 / N`), and the deterministic report
content hash.

## Persistence and security

Migration `20261201203915_create_official_handicap_ledger.sql` creates
`official_handicap_ledger` and `official_handicap_ledger_reports`.

- Both tables enable RLS.
- `anon` and `authenticated` receive no privileges.
- The backend `service_role` may only `SELECT` and `INSERT`.
- An append-only trigger rejects `UPDATE` and `DELETE`; table privileges also
  explicitly revoke `TRUNCATE` from `service_role`, `PUBLIC`, `anon`, and
  `authenticated`.
- The database enforces `production_influence = false` and
  `paper_sim_only = true`.

The daily runner writes canonical Supabase rows and the dated report first in
an independent, non-fatal evidence block after packet persistence. Local JSON
diagnostics are attempted only after those durable writes and have their own
`WRITTEN` / `FAILED` status. A diagnostics failure therefore cannot prevent a
durable ledger insert. A durable ledger persistence failure is reported as
`FAIL_CLOSED` for this evidence lane and cannot mutate the existing packet or
affect Prime scoring. If runner rows insert but the dated report fails, the
runner records are retained and status is explicitly
`ROWS_PERSISTED_REPORT_FAILED`; diagnostics are not attempted in that state.

## Consumption boundary

The current status of every ledger field is **CAPTURED_NOT_CONSUMED**. A later
challenger may consume a separately fitted and forward-validated factual
feature family, but that is outside this contract. It requires explicit
selection-versioning, holdout evidence, a dashboard label, and governance
approval before any production use.

## Operator checks

For a future race day, verify:

1. the dated `official_handicap_ledger` rows have the expected canonical
   runner count and source hashes;
2. `captured_pre_off` and `coverage_status` are displayed rather than
   silently treated as complete;
3. the associated dated coverage report exists;
4. no row has `production_influence = true`; and
5. the migration was applied through the normal reviewed deployment path.

The migration is code until a separately authorised deployment applies it;
there is no retroactive creation of pre-off evidence for prior racedays.
