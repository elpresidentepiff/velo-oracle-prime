-- Official Handicap Ledger: immutable pre-off racing-rule facts only.
--
-- This is deliberately separate from velo_verdicts and immutable packet tables.
-- It records what the official handicap/racecard stated at capture time; no
-- probability, selection, provider prediction, or post-race fact belongs here.

create table if not exists public.official_handicap_ledger (
  id bigint generated always as identity primary key,
  race_date date not null,
  race_id text not null,
  horse_id text not null,
  horse_name text null,
  ledger_schema_version text not null,
  input_sha256 text not null check (input_sha256 ~ '^[0-9a-f]{64}$'),
  source text not null,
  source_captured_at timestamptz null,
  race_off_time_utc timestamptz null,
  captured_pre_off boolean not null default false,
  coverage_status text not null check (coverage_status in ('COMPLETE', 'PARTIAL')),
  missing_fields jsonb not null default '[]'::jsonb,
  field_coverage jsonb not null,
  official_rating integer null check (official_rating > 0),
  rating_band_raw text null,
  rating_band_lower integer null check (rating_band_lower >= 0),
  rating_band_upper integer null check (rating_band_upper >= 0),
  is_handicap boolean not null,
  carried_weight_lbs integer null check (carried_weight_lbs > 0),
  top_weight_lbs integer null check (top_weight_lbs > 0),
  pounds_from_top integer null check (pounds_from_top >= 0),
  out_of_handicap boolean null,
  above_rating_band boolean null,
  wfa_allowance_lbs integer null check (wfa_allowance_lbs >= 0),
  jockey_claim_lbs integer null check (jockey_claim_lbs >= 0),
  penalty_lbs integer null check (penalty_lbs >= 0),
  race_class text null,
  race_type text null,
  course text null,
  course_id text null,
  distance_f text null,
  going text null,
  surface text null,
  field_size integer not null check (field_size >= 0),
  provenance jsonb not null,
  code_sha text not null,
  production_influence boolean not null default false check (production_influence = false),
  paper_sim_only boolean not null default true check (paper_sim_only = true),
  created_at timestamptz not null default now(),
  check (rating_band_upper is null or rating_band_lower is null or rating_band_lower <= rating_band_upper),
  check (top_weight_lbs is null or carried_weight_lbs is null or top_weight_lbs >= carried_weight_lbs),
  unique (race_id, horse_id, input_sha256)
);

create index if not exists official_handicap_ledger_date_race_idx
  on public.official_handicap_ledger (race_date, race_id);
create index if not exists official_handicap_ledger_coverage_idx
  on public.official_handicap_ledger (race_date, coverage_status);
create index if not exists official_handicap_ledger_handicap_idx
  on public.official_handicap_ledger (race_date, is_handicap)
  where is_handicap;

comment on table public.official_handicap_ledger is
  'Append-only official handicap/racecard facts captured before a race. Shadow evidence only; cannot alter Prime.';
comment on column public.official_handicap_ledger.captured_pre_off is
  'True only when an explicitly-zoned source capture timestamp is strictly before the resolved race off time.';

create table if not exists public.official_handicap_ledger_reports (
  id bigint generated always as identity primary key,
  race_date date not null,
  report_sha256 text not null check (report_sha256 ~ '^[0-9a-f]{64}$'),
  schema_version text not null,
  report_schema_version text not null,
  runner_count integer not null check (runner_count >= 0),
  race_count integer not null check (race_count >= 0),
  pre_off_safe_count integer not null check (pre_off_safe_count >= 0),
  coverage_status_counts jsonb not null,
  declared_coverage_fields jsonb not null,
  field_coverage jsonb not null,
  code_sha text not null,
  production_influence boolean not null default false check (production_influence = false),
  paper_sim_only boolean not null default true check (paper_sim_only = true),
  created_at timestamptz not null default now(),
  check (pre_off_safe_count <= runner_count),
  unique (race_date, report_sha256)
);

comment on table public.official_handicap_ledger_reports is
  'Append-only dated coverage reports for official_handicap_ledger; does not assert model consumption.';

alter table public.official_handicap_ledger enable row level security;
alter table public.official_handicap_ledger_reports enable row level security;
revoke all on table public.official_handicap_ledger, public.official_handicap_ledger_reports from public;
revoke all on public.official_handicap_ledger, public.official_handicap_ledger_reports from anon, authenticated;
grant select, insert on public.official_handicap_ledger, public.official_handicap_ledger_reports to service_role;
revoke update, delete, truncate, references, trigger on public.official_handicap_ledger, public.official_handicap_ledger_reports from service_role;
revoke all on sequence public.official_handicap_ledger_id_seq, public.official_handicap_ledger_reports_id_seq from public;
revoke all on sequence public.official_handicap_ledger_id_seq, public.official_handicap_ledger_reports_id_seq from anon, authenticated;
grant usage, select on sequence public.official_handicap_ledger_id_seq, public.official_handicap_ledger_reports_id_seq to service_role;

create or replace function public.block_official_handicap_ledger_mutation()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  raise exception 'official handicap ledger evidence is append-only';
end;
$$;

drop trigger if exists official_handicap_ledger_append_only on public.official_handicap_ledger;
create trigger official_handicap_ledger_append_only
before update or delete on public.official_handicap_ledger
for each row execute function public.block_official_handicap_ledger_mutation();

drop trigger if exists official_handicap_ledger_reports_append_only on public.official_handicap_ledger_reports;
create trigger official_handicap_ledger_reports_append_only
before update or delete on public.official_handicap_ledger_reports
for each row execute function public.block_official_handicap_ledger_mutation();
