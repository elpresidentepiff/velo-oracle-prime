-- Append-only record of the live pick's price at T-30 and at the close (scripts/ops/capture_t30_prices.py).
CREATE TABLE IF NOT EXISTS public.pick_price_captures (
    race_id text NOT NULL,
    capture_kind text NOT NULL CHECK (capture_kind IN ('T30', 'CLOSE')),
    horse_id text NOT NULL,
    horse text NOT NULL,
    verdict_id uuid NOT NULL,
    verdict_generated_at timestamptz NOT NULL,
    off_at timestamptz NOT NULL,
    captured_at timestamptz NOT NULL,
    price_source text NOT NULL,
    provider_race_key text,
    price_dec numeric CHECK (price_dec > 1),
    quote_at timestamptz,
    quote_count integer,
    favourite_horse text,
    favourite_price_dec numeric,
    status text NOT NULL CHECK (status IN ('OK', 'STALE', 'NO_QUOTE')),
    PRIMARY KEY (race_id, capture_kind)
);
ALTER TABLE public.pick_price_captures ENABLE ROW LEVEL SECURITY;
REVOKE ALL PRIVILEGES ON TABLE public.pick_price_captures FROM public, anon, authenticated;
NOTIFY pgrst, 'reload schema';
