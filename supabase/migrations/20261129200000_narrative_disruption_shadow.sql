-- Narrative disruption shadow readings — one row per (race, runner, scoring run).
--
-- NarrativeDisruptionDetector has sat in app/intelligence/narrative_disruption.py without a call
-- path into score_race_velo_prime since the earliest intelligence modules. NARRATIVE-SHADOW-02
-- (2026-11-29) wires it in as a SHADOW: the story (champion_return, local_hero, media_darling,
-- breeding_royalty) plus disruption_risk, confidence, market_bias and whether a runner is "on
-- narrative" are written here. Sigma/learning will decide whether a flagged narrative predicts
-- anything over ~500 flagged picks.
--
-- Nothing in production writes to this table before the wire-in commit lands. The existing
-- `narrative_*` fields on other tables are not touched.
create table if not exists public.narrative_disruption_shadow (
    run_date date not null,
    race_id text not null,
    horse_id text,
    horse text,
    runner_key text generated always as (coalesce(horse_id, horse, '')) stored,
    story text,
    description text,
    disruption_risk numeric(5,4) not null default 0,
    confidence numeric(5,4) not null default 0,
    market_bias numeric(5,4) not null default 0,
    contrarian_opportunity boolean not null default false,
    on_narrative boolean not null default false,
    analysis text,
    generated_from_commit text,
    captured_at timestamptz not null default now(),
    primary key (run_date, race_id, runner_key)
);

create index if not exists idx_nds_date_race on public.narrative_disruption_shadow (run_date, race_id);
create index if not exists idx_nds_flag on public.narrative_disruption_shadow (run_date) where on_narrative;
create index if not exists idx_nds_story on public.narrative_disruption_shadow (story) where story is not null;
create index if not exists idx_nds_contrarian on public.narrative_disruption_shadow (run_date) where contrarian_opportunity;

comment on table public.narrative_disruption_shadow is
    'Per-runner narrative readings written by score_race_velo_prime shadow lane. SHADOW only: never alters velo_prime_prob or any scoring field. See src/velo/narrative_disruption_shadow.py.';
comment on column public.narrative_disruption_shadow.story is
    'One of: champion_return, local_hero, media_darling, breeding_royalty — or NULL when no dominant narrative detected';
comment on column public.narrative_disruption_shadow.disruption_risk is
    'Risk the narrative distorts rational pricing. 0.0 = none, 1.0 = maximum. >0.6 flips contrarian_opportunity';
comment on column public.narrative_disruption_shadow.market_bias is
    'Average odds compression on narrative runners vs field average. Positive = narrative runners priced shorter than the field';
