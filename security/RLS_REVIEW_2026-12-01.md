# RLS review — 2026-12-01

**Scope:** every `CREATE TABLE` in `supabase/**/*.sql`, plus `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` and `CREATE POLICY` statements.
**Method:** static review of the migration tree. No production Supabase changes were made.
**Result:** 64 public tables; 30 have RLS; 34 do not; 12 have RLS but no policy.

**Important:** static review cannot prove the live grant state. Supabase default privileges and migrations applied outside this repository can change who can read a table. The owner must verify with `pg_tables` and `pg_policies` (queries below).

---

## 1. Executive summary

| Finding | Count | Severity | Meaning |
|---|---:|---|---|
| Public tables created | 64 | — | All are in `public` |
| RLS enabled | 30 | — | 18 have at least one policy; 12 have none |
| RLS **not** enabled | 34 | **HIGH** | If anon/authenticated has any grant, all rows are readable |
| RLS enabled, no policy | 12 | MEDIUM | Deny-all for anon/authenticated; service_role still bypasses RLS. Verify this is intentional |
| Policies granting anon read | 2 | MEDIUM | `races` and `runners` have `TO anon USING (true)`; verify public-by-design |

The highest-risk unprotected tables are operational/learning tables, not just reference data:

- `velo_job_runs`, `velo_mission_control`, `velo_report_artifacts` — job/ops metadata.
- `velo_learning_events`, `canonical_learning_events`, `canonical_model_scorecards` — learning and model history.
- `market_manipulation_shadow`, `new_build_horse_passports`, `race_truth_audits` — shadow/audit data.
- `rp_ingestion_runs`, `rp_entity_aliases`, `runtime_overrides` — ingestion and runtime control data.
- `racing_horses`, `racing_jockeys`, `racing_trainers`, `racing_owners`, `racing_courses` — entity data.

If any of these has a `SELECT` grant to `anon` or `authenticated`, RLS is the only row-level control and it is absent.

---

## 2. Public tables without RLS (34)

| Table | Migration | Domain |
|---|---|---|
| `canonical_learning_events` | `20260706_create_canonical_learning_events.sql` | Learning |
| `canonical_model_scorecards` | `20260706_create_canonical_model_scorecards.sql` | Model |
| `course_distance_stats_window` | `005_deterministic_feature_mart.sql` | Feature mart |
| `horse_mark_profile` | `20260412_005_rpdc_tables.sql` | Horse profile |
| `jockey_stats_window` | `005_deterministic_feature_mart.sql` | Feature mart |
| `jt_combo_stats_window` | `005_deterministic_feature_mart.sql` | Feature mart |
| `market_manipulation_shadow` | `20261129120000_market_manipulation_shadow.sql` | Shadow |
| `new_build_horse_passports` | `20260913_001_velo_daily_artifacts.sql` | Passport |
| `race_truth_audits` | `20260405_004_race_truth_audits.sql` | Audit |
| `racing_courses` | `20260412_004_racing_profiles.sql` | Entity |
| `racing_horse_runs` | `20260412_005_rpdc_tables.sql` | Results |
| `racing_horses` | `20260412_004_racing_profiles.sql` | Entity |
| `racing_jockeys` | `20260412_004_racing_profiles.sql` | Entity |
| `racing_owners` | `20260412_004_racing_profiles.sql` | Entity |
| `racing_today_cards` | `20260412_004_racing_profiles.sql` | Racecard |
| `racing_today_runners` | `20260412_004_racing_profiles.sql` | Racecard |
| `racing_trainers` | `20260412_004_racing_profiles.sql` | Entity |
| `rp_entity_aliases` | `20260413_002_rp_phase_a_schema.sql` | Identity |
| `rp_ingestion_runs` | `20260413_002_rp_phase_a_schema.sql` | Ingestion |
| `rp_jockey_stats` | `20260413_002_rp_phase_a_schema.sql` | Stats |
| `rp_trainer_stats` | `20260413_002_rp_phase_a_schema.sql` | Stats |
| `runner_release_candidates` | `20260412_005_rpdc_tables.sql` | Release |
| `runtime_overrides` | `20260411_002_runtime_overrides.sql` | Runtime control |
| `today_rpdc_tags` | `20260412_005_rpdc_tables.sql` | Tags |
| `trainer_campaign_profile` | `20260412_005_rpdc_tables.sql` | Trainer |
| `trainer_owner_patterns` | `20260412_005_rpdc_tables.sql` | Trainer/owner |
| `trainer_stats_window` | `005_deterministic_feature_mart.sql` | Feature mart |
| `velo_council_runs` | `20260913_001_velo_daily_artifacts.sql` | Council |
| `velo_doctrine_registry` | `20260415_001_velo_doctrine_registry.sql` | Doctrine |
| `velo_job_runs` | `20260513_create_velo_job_runs.sql` | Ops |
| `velo_learning_events` | `20260513_create_velo_learning_events.sql` | Learning |
| `velo_mission_control` | `20260913_001_velo_daily_artifacts.sql` | Ops |
| `velo_model_comparison_ledger` | `20260913_001_velo_daily_artifacts.sql` | Model |
| `velo_report_artifacts` | `20260913_001_velo_daily_artifacts.sql` | Reports |

This list is the ratchet baseline in `security/RLS_BASELINE.txt`. A new public table without RLS fails `tests/security/test_rls_static.py`.

---

## 3. RLS enabled but no policy (12)

These are deny-all for `anon` and `authenticated` (service_role bypasses RLS). That is safe by default, but may break a dashboard or API that expects to read them. Verify each is intentionally service-role-only.

`formfav_factual_captures`, `formfav_rich_context_manifests`, `formfav_sigma_audits`, `formfav_track_bias`, `horse_history_shadow`, `rich_context_challenger_scores`, `rich_context_shadow_packets`, `rp_arrival_snapshot_facts`, `world_learning_events`, `world_model_scorecards`, `world_pipeline_runs`, `world_sigma_audits`.

---

## 4. Existing policies worth reviewing

| Table | Policy | Concern |
|---|---|---|
| `races` | `anon_read_races` `FOR SELECT TO anon USING (true)` | Anyone with the anon key can read every race row |
| `runners` | `anon_read_runners` `FOR SELECT TO anon USING (true)` | Anyone with the anon key can read every runner row |
| `races`, `runners` | `service_role_all_*` | Expected; service_role bypasses RLS anyway |
| `import_batches`, `import_files`, `runner_form_lines` | `TO authenticated` read | Any signed-in user can read; verify this is intended |
| `shadow_audit_log`, `shadow_watermarks`, `velo_shadow_rank_movement`, `velo_shadow_results` | `shadow_lab_full` / `prod_read` | Verify the role predicates, not just the policy names |

The migration `20260104_phase1_ingestion_spine.sql` contains:

```sql
GRANT SELECT ON ALL TABLES IN SCHEMA public TO authenticated;
GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role;
```

`GRANT ... ON ALL TABLES` applies to tables that exist when it runs. Later tables need explicit grants or Supabase default privileges. Do not assume the grant state; query it.

---

## 5. Owner verification (read-only)

Run in the Supabase SQL editor:

```sql
-- 1. RLS state for every public table
select schemaname, tablename, rowsecurity
from pg_tables
where schemaname = 'public'
order by tablename;

-- 2. Every policy, role and predicate
select schemaname, tablename, policyname, roles, cmd, qual, with_check
from pg_policies
where schemaname = 'public'
order by tablename, policyname;

-- 3. Table grants to anon/authenticated
select table_schema, table_name, grantee, privilege_type
from information_schema.role_table_grants
where table_schema = 'public'
  and grantee in ('anon', 'authenticated')
order by table_name, grantee, privilege_type;
```

Then run the anon-access probe:

```bash
export SUPABASE_URL="https://ltbsxbvfsxtnharjvqcm.supabase.co"
export SUPABASE_ANON_KEY="<anon-key>"
python scripts/security/verify_supabase_anon_access.py
```

The probe prints status and row counts only. A sensitive table returning rows to anon is a finding.

---

## 6. Proposed remediation (not applied)

`security/proposed/2026-12-01_enable_rls_unprotected_tables.sql` enables RLS on the 34 tables and leaves them deny-all for anon/authenticated. It is deliberately outside `supabase/migrations/` so no deploy tool applies it automatically.

**Do not apply it until the owner has:**

1. Captured the three queries above.
2. Identified which tables the dashboard/API must read with anon/authenticated.
3. Added explicit, least-privilege policies for those reads.
4. Tested in a staging project.

Enabling RLS without the read policies will break any anon/authenticated consumer. That is safer than leaving the tables open, but it is still an outage if done blind.

---

## 7. Change log

| Date | Change |
|---|---|
| 2026-12-01 | Static review created; ratchet baseline and proposed SQL added. No production changes. |
