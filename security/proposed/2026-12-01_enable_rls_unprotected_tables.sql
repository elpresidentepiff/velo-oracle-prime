-- PROPOSED — DO NOT APPLY BLIND.
--
-- Enables RLS on the 34 public tables identified by the 2026-12-01 static
-- review. It deliberately lives outside supabase/migrations/ so no deploy
-- tool can apply it automatically.
--
-- Before applying:
--   1. Capture pg_tables, pg_policies and information_schema.role_table_grants.
--   2. Decide which tables anon/authenticated must read.
--   3. Add least-privilege SELECT policies for those reads.
--   4. Test in a staging project.
--
-- With no policy, anon/authenticated are denied. service_role still bypasses
-- RLS. That is the safe default, but it may break a dashboard that reads these
-- tables with the anon key.

begin;

alter table public.canonical_learning_events enable row level security;
alter table public.canonical_model_scorecards enable row level security;
alter table public.course_distance_stats_window enable row level security;
alter table public.horse_mark_profile enable row level security;
alter table public.jockey_stats_window enable row level security;
alter table public.jt_combo_stats_window enable row level security;
alter table public.market_manipulation_shadow enable row level security;
alter table public.new_build_horse_passports enable row level security;
alter table public.race_truth_audits enable row level security;
alter table public.racing_courses enable row level security;
alter table public.racing_horse_runs enable row level security;
alter table public.racing_horses enable row level security;
alter table public.racing_jockeys enable row level security;
alter table public.racing_owners enable row level security;
alter table public.racing_today_cards enable row level security;
alter table public.racing_today_runners enable row level security;
alter table public.racing_trainers enable row level security;
alter table public.rp_entity_aliases enable row level security;
alter table public.rp_ingestion_runs enable row level security;
alter table public.rp_jockey_stats enable row level security;
alter table public.rp_trainer_stats enable row level security;
alter table public.runner_release_candidates enable row level security;
alter table public.runtime_overrides enable row level security;
alter table public.today_rpdc_tags enable row level security;
alter table public.trainer_campaign_profile enable row level security;
alter table public.trainer_owner_patterns enable row level security;
alter table public.trainer_stats_window enable row level security;
alter table public.velo_council_runs enable row level security;
alter table public.velo_doctrine_registry enable row level security;
alter table public.velo_job_runs enable row level security;
alter table public.velo_learning_events enable row level security;
alter table public.velo_mission_control enable row level security;
alter table public.velo_model_comparison_ledger enable row level security;
alter table public.velo_report_artifacts enable row level security;

commit;

-- Verification after applying:
-- select schemaname, tablename, rowsecurity
-- from pg_tables
-- where schemaname = 'public'
-- order by tablename;
