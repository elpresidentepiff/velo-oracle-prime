-- Market manipulation shadow readings — one row per (race, runner, scoring run).
--
-- The MarketManipulationDetector has existed since the earliest intelligence modules but did not
-- reach the live scoring lane. From 2026-11-29 it is attached to each Prime row as a shadow
-- reading. This table is the durable projection of those readings: Sigma/learning will measure
-- whether a flagged pattern predicts anything, and the dashboard can surface the race-level
-- status without reading full_analysis.
--
-- Nothing in production writes to this table yet — the wire-in commit creates the rows. We keep
-- the existing manipulation_alerts table untouched; it had no writer and a loose schema with no
-- race lineage.
create table if not exists public.market_manipulation_shadow (
    run_date date not null,
    race_id text not null,
    horse_id text,
    horse text,
    runner_key text generated always as (coalesce(horse_id, horse, '')) stored,
    provider_race_key text,
    off_time_utc timestamptz,
    snapshot_count integer not null default 0,
    status text not null,
    flag boolean not null default false,
    confidence numeric(5,4) not null default 0,
    pattern text,
    risk_level text,
    recommended_action text,
    generated_from_commit text,
    captured_at timestamptz not null default now(),
    primary key (run_date, race_id, runner_key)
);

create index if not exists idx_mms_date_race on public.market_manipulation_shadow (run_date, race_id);
create index if not exists idx_mms_flag on public.market_manipulation_shadow (run_date) where flag;
create index if not exists idx_mms_pattern on public.market_manipulation_shadow (pattern) where pattern is not null;

comment on table public.market_manipulation_shadow is
    'Pre-off market-manipulation readings per runner, written by score_race_velo_prime shadow lane. SHADOW only: this never alters velo_prime_prob or any scoring field. See src/velo/market_manipulation_shadow.py.';
comment on column public.market_manipulation_shadow.status is
    'OK | INSUFFICIENT_SNAPSHOTS | NO_SNAPSHOTS | NO_PROVIDER_KEY | DISABLED | ERROR';
comment on column public.market_manipulation_shadow.pattern is
    'One of: late_plunge, coordinated_drift, artificial_support, steam_move — or NULL when not flagged';
