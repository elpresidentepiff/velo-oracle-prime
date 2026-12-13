-- Add sqpe_v18 dual shadow lane columns to runner_prediction_snapshots.
-- sqpe_v18_clean_prob  — 15-feature clean model (no SP, no RPR, no doctrine). Honest floor.
-- sqpe_v18_sp_prob     — 20-feature SP challenger (adds best_odds_decimal as sp_dec proxy).
-- Both are shadow-only. Neither feeds velo_prime_prob, decision_tier, or execution.

ALTER TABLE public.runner_prediction_snapshots
    ADD COLUMN IF NOT EXISTS sqpe_v18_clean_prob  NUMERIC(8,6),
    ADD COLUMN IF NOT EXISTS sqpe_v18_sp_prob      NUMERIC(8,6);

COMMENT ON COLUMN public.runner_prediction_snapshots.sqpe_v18_clean_prob IS
    'sqpe_v18_clean shadow score: 15 features, no SP/RPR/doctrine. Shadow-only, never affects Prime prob.';
COMMENT ON COLUMN public.runner_prediction_snapshots.sqpe_v18_sp_prob IS
    'sqpe_v18_sp_challenger shadow score: 20 features, SP group via best_odds_decimal. Shadow-only.';
