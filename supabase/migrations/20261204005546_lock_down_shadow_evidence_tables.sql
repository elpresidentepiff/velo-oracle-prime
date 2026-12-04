-- Applied to production on 2026-12-04; preserve service_role access.
alter table public.market_manipulation_shadow enable row level security;
alter table public.narrative_disruption_shadow enable row level security;
revoke all privileges on table public.market_manipulation_shadow, public.narrative_disruption_shadow from public, anon, authenticated;
