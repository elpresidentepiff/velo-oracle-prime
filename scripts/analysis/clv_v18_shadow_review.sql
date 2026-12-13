-- CLV review for sqpe_v18 shadow models — run after Dec 27 2026
-- Purpose: compare model probability vs market-implied probability at BSP,
--          and confirm odds captured before the off (odds_timestamp_before_off = true).
--
-- Join path: runner_prediction_snapshots (model scores)
--            -> canonical_model_scorecards (captured_odds_dec, bsp_dec, result)
-- Join key:  race_id + horse_id
-- NOTE: runner_prediction_snapshots uses rank 0 = top pick (0-based).
--       canonical_model_scorecards uses rank 1 = top pick (1-based).
--       Join on race_id + horse_id directly — do NOT join on rank.

WITH snapshots AS (
    SELECT
        s.race_id,
        s.horse_id,
        s.horse,
        s.run_date                          AS race_date,
        s.created_at                        AS scored_at,
        s.sqpe_v18_clean_prob,
        s.sqpe_v18_sp_prob,
        s.sp_dec                            AS model_sp_dec,
        s.velo_prime_prob,
        s.decision_tier,
        s.is_aw
    FROM public.runner_prediction_snapshots s
    WHERE s.run_date >= '2026-12-13'          -- shadow lanes live from this date
      AND s.sqpe_v18_sp_prob IS NOT NULL
),
prices AS (
    SELECT DISTINCT ON (c.race_id, c.horse_id)
        c.race_id,
        c.horse_id,
        c.captured_odds_dec,
        c.odds_capture_ts,
        c.odds_timestamp_before_off,
        c.bsp_dec,
        c.settled_sp_dec,
        c.win,
        c.result_position,
        c.subject_outcome_status
    FROM public.canonical_model_scorecards c
    WHERE c.run_date >= '2026-12-13'
      AND c.horse_id IS NOT NULL
    ORDER BY c.race_id, c.horse_id, c.created_at DESC
)
SELECT
    s.race_date,
    s.race_id,
    s.horse,
    s.horse_id,

    -- Model probabilities
    s.sqpe_v18_clean_prob,
    s.sqpe_v18_sp_prob,
    s.velo_prime_prob,
    s.decision_tier,
    s.is_aw,

    -- Odds at prediction time
    p.captured_odds_dec,
    p.odds_capture_ts,
    p.odds_timestamp_before_off,          -- must be TRUE for valid CLV

    -- Settlement
    p.bsp_dec,
    p.settled_sp_dec,
    p.win,
    p.result_position,
    p.subject_outcome_status,

    -- CLV: captured_odds / bsp - 1  (positive = we captured better than BSP)
    CASE WHEN p.bsp_dec IS NOT NULL AND p.bsp_dec > 1 AND p.captured_odds_dec IS NOT NULL
         THEN ROUND((p.captured_odds_dec / p.bsp_dec - 1)::NUMERIC, 4)
    END                                   AS clv,

    -- Market-implied probability at BSP
    CASE WHEN p.bsp_dec IS NOT NULL AND p.bsp_dec > 1
         THEN ROUND((1.0 / p.bsp_dec)::NUMERIC, 4)
    END                                   AS bsp_implied_prob,

    -- Model overlay vs BSP  (positive = model thinks it's more likely than BSP implies)
    CASE WHEN p.bsp_dec IS NOT NULL AND p.bsp_dec > 1
         THEN ROUND((s.sqpe_v18_sp_prob - 1.0 / p.bsp_dec)::NUMERIC, 4)
    END                                   AS sp_model_overlay

FROM snapshots s
JOIN prices p USING (race_id, horse_id)
WHERE p.odds_timestamp_before_off IS DISTINCT FROM false   -- exclude post-off captures
ORDER BY s.race_date, s.race_id, s.sqpe_v18_sp_prob DESC;

-- ── Aggregate CLV by surface (run this separately after Dec 27) ──────────────
-- SELECT
--     is_aw,
--     COUNT(*)                            AS runners,
--     COUNT(CASE WHEN win THEN 1 END)     AS wins,
--     ROUND(AVG(clv)::NUMERIC, 4)         AS avg_clv,
--     ROUND(AVG(sp_model_overlay)::NUMERIC, 4)  AS avg_model_overlay,
--     ROUND(AVG(sqpe_v18_sp_prob)::NUMERIC, 4)  AS avg_sp_prob,
--     ROUND(AVG(bsp_implied_prob)::NUMERIC, 4)  AS avg_bsp_prob
-- FROM (above query) t
-- WHERE clv IS NOT NULL
-- GROUP BY is_aw;
