-- P4 signal ledger: the exact queries behind Bible section 6 (read-only SELECTs; run in the Supabase SQL editor).
-- Date window: verdicts generated on/after 2026-09-01. Results come from racing_horse_runs (is_win, sp_dec), which is
-- current to the latest racing day; its race_id and horse_id match the numeric ids stored in velo_verdicts.
-- Rules: latest verdict per race; only races where the matched field has 4+ runners and exactly one winner.
-- "winner_rank_pct": where the actual winner ranked under the signal, 0 = first, 0.5 = chance.

-- Q1. Signal ledger: each signal's top pick per race, against actual outcomes, with the market favourite as baseline.
with lv as (
  select distinct on (race_id) race_id, full_analysis
  from velo_verdicts
  where generated_at >= '2026-09-01' and jsonb_typeof(full_analysis) = 'object'
  order by race_id, generated_at desc),
preds as (
  select lv.race_id, p->>'horse_id' horse_id,
         (p->>'velo_prime_prob')::numeric vp, (p->>'sqpe_v17_prob')::numeric sqpe,
         (p->>'improvement_score')::numeric imp, (p->>'market_deception_score')::numeric mds,
         (p->>'place_prob')::numeric place, (p->>'sqpe_no_rpr_shadow_prob')::numeric norpr,
         (p->>'sqpe_v18_clean_prob')::numeric v18c, (p->>'sqpe_v18_sp_prob')::numeric v18s
  from lv, jsonb_array_elements(lv.full_analysis->'predictions') p),
j as (
  select preds.*, r.is_win, r.sp_dec
  from preds join racing_horse_runs r on r.race_id = preds.race_id and r.horse_id = preds.horse_id),
ok as (
  select race_id from j group by race_id
  having count(*) filter (where is_win) = 1 and count(*) >= 4),
jj as (select j.* from j join ok using (race_id)),
lng as (
  select race_id, is_win, sp_dec, s.name, s.val
  from jj cross join lateral (values
    ('vp (live)', vp), ('sqpe_v17', sqpe), ('improvement', imp), ('mds', mds), ('place_prob', place),
    ('no_rpr_shadow', norpr), ('v18_clean', v18c), ('v18_sp', v18s),
    ('FAVOURITE (1/SP)', case when sp_dec > 0 then 1.0 / sp_dec end)) s(name, val)
  where s.val is not null),
rk as (
  select *, rank() over (partition by race_id, name order by val desc) r,
         count(*) over (partition by race_id, name) n
  from lng)
select name, count(distinct race_id) races,
  round(100.0 * count(*) filter (where r = 1 and is_win) / nullif(count(*) filter (where r = 1), 0), 1) top_win_pct,
  round(100.0 * sum(case when is_win then sp_dec - 1 else -1 end) filter (where r = 1 and sp_dec >= 1)
        / nullif(count(*) filter (where r = 1 and sp_dec >= 1), 0), 1) top_roi_pct_at_official_sp,
  round(avg((r - 1.0) / nullif(n - 1, 0)) filter (where is_win), 3) winner_rank_pct,
  round(100.0 * count(*) filter (where is_win and r <= 3) / nullif(count(*) filter (where is_win), 0), 1) winner_in_top3_pct
from rk group by name order by top_win_pct desc;

-- Q2. Is the stored pick the max-VP horse? (answer on 2026-12-23: yes, 100% of 2,935 races) and its record.
with lv as (
  select distinct on (race_id) race_id, top_rank_horse_id, full_analysis
  from velo_verdicts
  where generated_at >= '2026-09-01' and jsonb_typeof(full_analysis) = 'object'
  order by race_id, generated_at desc),
runs as (select race_id, horse_id, is_win, sp_dec from racing_horse_runs),
ok as (
  select race_id from runs where race_id in (select race_id from lv)
  group by race_id having count(*) filter (where is_win) = 1 and count(*) >= 4),
pick as (
  select lv.race_id, lv.top_rank_horse_id, r.is_win, r.sp_dec,
         (select p->>'horse_id' from jsonb_array_elements(lv.full_analysis->'predictions') p
          order by (p->>'velo_prime_prob')::numeric desc nulls last limit 1) maxvp_horse
  from lv join ok using (race_id) join runs r on r.race_id = lv.race_id and r.horse_id = lv.top_rank_horse_id)
select count(*) races, round(100.0 * avg(is_win::int), 1) win_pct,
  round(100.0 * sum(case when is_win then sp_dec - 1 else -1 end) filter (where sp_dec >= 1)
        / nullif(count(*) filter (where sp_dec >= 1), 0), 1) roi_pct_at_official_sp,
  round(100.0 * avg((top_rank_horse_id = maxvp_horse)::int), 1) pct_pick_is_max_vp
from pick;

-- Q3. Reconcile sigma's recorded price with the official SP for the same picks.
-- (2026-12-23: win flags agree 99.7%; sigma pick_sp averages 6.25 vs official SP 7.48; ROI -7.0% vs -19.1%.)
-- pick_sp is the sp_dec stored on the verdict when the pick was frozen (scripts/ops/run_results_sigma.py,
-- _extract_pick_sp_from_prediction): a price at pick time, NOT the starting price.
with lv as (
  select distinct on (race_id) race_id, top_rank_horse_id from velo_verdicts
  where generated_at >= '2026-09-01' order by race_id, generated_at desc),
s as (
  select distinct on (race_id) race_id, top_strike_correct w, pick_sp::numeric psp from sigma_audits
  where event_type = 'sigma_reconciliation' and top_strike_correct is not null and pick_sp is not null
    and date >= '2026-09-01' order by race_id, created_at desc),
runs as (select race_id, horse_id, is_win, sp_dec from racing_horse_runs where sp_dec >= 1),
j as (
  select s.w sigma_win, s.psp sigma_sp, r.is_win runs_win, r.sp_dec runs_sp
  from lv join s using (race_id) join runs r on r.race_id = lv.race_id and r.horse_id = lv.top_rank_horse_id)
select count(*) races_in_both,
  round(100.0 * avg((sigma_win = runs_win)::int), 1) win_flag_agree_pct,
  round(avg(sigma_sp), 2) avg_sigma_price, round(avg(runs_sp), 2) avg_official_sp,
  round(100.0 * sum(case when sigma_win then sigma_sp - 1 else -1 end) / count(*), 1) roi_at_pick_time_price,
  round(100.0 * sum(case when runs_win then runs_sp - 1 else -1 end) / count(*), 1) roi_at_official_sp
from j;

-- Q4. The governed record: canonical scorecards, main lane, rank 1.
-- (2026-12-23: 2,957 picks, 23.4% winners, ROI -18.5% at settled SP on 1,841 priced picks; only 638 official-eligible.)
select count(*) rank1_rows, count(*) filter (where official_evaluation_eligible) eligible,
  round(100.0 * avg(win::int), 1) win_pct, count(settled_sp_dec) with_settled_sp,
  round(avg(settled_sp_dec), 2) avg_settled_sp,
  round(100.0 * sum(case when win then settled_sp_dec - 1 else -1 end) filter (where settled_sp_dec >= 1)
        / nullif(count(*) filter (where settled_sp_dec >= 1), 0), 1) roi_at_settled_sp
from canonical_model_scorecards
where model_name = 'MAIN_VELO_PRIME' and lane_name = 'main' and rank = 1
  and run_date >= '2026-09-01' and win is not null;

-- Q5. Pick-time-price record by month and tier (what sigma_audits itself reports). NOT starting price.
with g as (
  select date, decision_tier, top_strike_correct w,
         case when top_strike_correct then pick_sp::numeric - 1 else -1 end p
  from sigma_audits
  where event_type = 'sigma_reconciliation' and top_strike_correct is not null
    and pick_sp is not null and pick_sp::numeric >= 1)
select to_char(date, 'YYYY-MM') m, count(*) races, round(100.0 * avg(w::int), 1) win_pct,
  round(100.0 * sum(p) / count(*), 1) roi_pct_at_pick_time_price
from g group by 1 order by 1;

-- Q6. Every model and lane, governed record: rank-1 pick per race, ROI at the settled starting price.
-- (2026-12-23: no lane is profitable; best MARKET_BLIND_CORE_SHADOW_V1 -11.2%; live MAIN_VELO_PRIME -18.5%.)
-- Lanes with fewer than 30 picks are hidden. SQPE_V18_* lanes have only 5 days (since 2026-12-18).
select model_name, lane_name, count(*) picks, count(distinct run_date) days, min(run_date)::text first_day,
  round(100.0 * avg(win::int), 1) win_pct, count(settled_sp_dec) priced,
  round(100.0 * sum(case when win then settled_sp_dec - 1 else -1 end) filter (where settled_sp_dec >= 1)
        / nullif(count(*) filter (where settled_sp_dec >= 1), 0), 1) roi_at_settled_sp,
  round(avg(settled_sp_dec), 2) avg_sp, count(*) filter (where official_evaluation_eligible) eligible
from canonical_model_scorecards
where rank = 1 and win is not null and run_date >= '2026-09-01'
group by 1, 2 having count(*) >= 30 order by win_pct desc;

-- Q7. Over time: the live pick's win rate against the favourite's on the SAME races, by month (sigma graded races).
-- (2026-12-23: the pick trails the favourite by 8-15 points in every month with data; there is no collapse.)
with fav as (select race_id, (array_agg(is_win order by sp_dec asc))[1] fav_win
             from racing_horse_runs where sp_dec >= 1 group by race_id)
select to_char(s.date, 'YYYY-MM') m, count(*) graded_races, round(100.0 * avg(s.top_strike_correct::int), 1) pick_win_pct,
  count(f.race_id) races_with_fav, round(100.0 * avg(f.fav_win::int), 1) fav_win_pct
from sigma_audits s left join fav f on f.race_id = s.race_id
where s.event_type = 'sigma_reconciliation' and s.top_strike_correct is not null
group by 1 order by 1;

-- Q8. How much information each verdict carries, and how much of it enters the score, by month.
-- (2026-12-23: fields per runner grew 35 -> 136 from March to December; active score components stayed about 3.)
select to_char(generated_at, 'YYYY-MM') m, count(*) verdicts,
  round(avg(case when jsonb_typeof(full_analysis) = 'object' then (select count(*) from jsonb_object_keys(full_analysis->'predictions'->0))
                 when jsonb_typeof(full_analysis) = 'array' then (select count(*) from jsonb_object_keys(full_analysis->0)) end), 0) fields_per_runner,
  round(avg(cardinality(active_components)), 1) avg_active_components
from velo_verdicts group by 1 order by 1;

-- Q9. Frame (top-3) rate and win rate of every lane's rank-1 pick, governed record, 2026-09-01 on. (Run Q6 with frame added.)
select model_name, lane_name, count(*) picks, round(100.0*avg(win::int),1) win_pct, round(100.0*avg(frame::int),1) frame_pct,
  round(avg(settled_sp_dec),1) avg_sp
from canonical_model_scorecards
where rank = 1 and win is not null and frame is not null and run_date >= '2026-09-01'
group by 1, 2 having count(*) >= 100 order by frame_pct desc;

-- Q10. The three Old VELO roles together (WIN + PLACE + LONGSHOT, rank-1 each) against the market's three shortest-priced
-- horses in the same races. (2026-12-23, 2,557 races: Old VELO any-win 48.5%, any-top-3 85.2%, back-all-three win ROI -23.2%;
-- market three: any-win 69.8%, any-top-3 94.8%, ROI -13.8%.)  Roles always pick 3 different horses.
with r as (select race_id, model_name, horse_id, win, frame, settled_sp_dec from canonical_model_scorecards
           where rank = 1 and model_name in ('OLD_VELO_WIN_ROLE','OLD_VELO_PLACE_ROLE','OLD_VELO_LONGSHOT_ROLE')
             and win is not null and frame is not null and run_date >= '2026-09-01'),
per as (select race_id, count(distinct horse_id) horses, bool_or(win) any_win, bool_or(frame) any_frame, count(*) filter (where frame) frames_n
        from r group by race_id having count(distinct model_name) = 3)
select count(*) races, round(avg(horses),2) avg_distinct_horses, round(100.0*avg(any_win::int),1) any_win_pct,
       round(100.0*avg(any_frame::int),1) any_frame_pct, round(avg(frames_n),2) avg_frames_per_race from per;

-- Q11. Place-only economics by confidence segment, fields of 8+ runners, official SP. ASSUMES 3 places at 1/4 odds
-- (or 1/5): real each-way terms vary by race and bookmaker and are NOT stored, so this is a bracket, not a measurement.
-- (2026-12-23: vp>=0.30 picks n=1,213, frame 55.6%, place ROI -1.0% at 1/4 or -9.9% at 1/5; favourite n=1,985, frame 66.0%,
-- -5.8% / -11.9%. Standard error about 3.4 points: not distinguishable from break-even.)
with lv as (select distinct on (race_id) race_id, top_rank_horse_id,
              (select max((p->>'velo_prime_prob')::numeric) from jsonb_array_elements(full_analysis->'predictions') p) vp
            from velo_verdicts where generated_at >= '2026-09-01' and jsonb_typeof(full_analysis) = 'object'
            order by race_id, generated_at desc),
runs as (select race_id, horse_id, is_win, position_int, sp_dec, count(*) over (partition by race_id) field
         from racing_horse_runs where sp_dec >= 1),
pick as (select lv.race_id, lv.vp, r.is_win, (r.position_int between 1 and 3) fr, r.sp_dec
         from lv join runs r on r.race_id = lv.race_id and r.horse_id = lv.top_rank_horse_id where r.field >= 8)
select case when vp >= 0.30 then 'vp>=0.30' when vp >= 0.20 then 'vp 0.20-0.30' else 'vp<0.20' end seg, count(*) n,
  round(100.0*avg(is_win::int),1) win_pct, round(100.0*avg(fr::int),1) frame_pct,
  round(100.0*sum(case when fr then (sp_dec-1)/4.0 else -1 end)/count(*),1) place_roi_quarter_odds,
  round(100.0*sum(case when fr then (sp_dec-1)/5.0 else -1 end)/count(*),1) place_roi_fifth_odds
from pick group by 1 order by 1;

-- Q12. Walk-forward segment scan: does any segment VELO records beat the favourite in BOTH halves?
-- Half 1 = verdicts generated Sep-Oct, half 2 = Nov-Dec 2026. Win bets at official SP; fav_roi = backing the favourite in the
-- same races. About 46 segments qualified (n >= 80 per half); the best by worst-half ROI is chase (+9.4%, then -1.8%).
-- NONE is positive in both halves. Searching ~46 segments, one or two look good by chance: a segment must hold OUT of sample.
select * from (
with lv as (select distinct on (race_id) race_id, generated_at, top_rank_horse_id, decision_tier, confidence_level, race_archetype,
              assigned_product, race_type,
              (select max((p->>'velo_prime_prob')::numeric) from jsonb_array_elements(full_analysis->'predictions') p) vp
            from velo_verdicts where generated_at >= '2026-09-01' and jsonb_typeof(full_analysis) = 'object'
            order by race_id, generated_at desc),
runs as (select race_id, horse_id, is_win, position_int, sp_dec, count(*) over (partition by race_id) field,
                row_number() over (partition by race_id order by sp_dec) rn
         from racing_horse_runs where sp_dec >= 1),
b as (select lv.*, p.is_win pw, (p.position_int between 1 and 3) pf, p.sp_dec psp, p.field, f.is_win fw, f.sp_dec fsp,
             (lv.top_rank_horse_id = f.horse_id) pick_is_fav, case when lv.generated_at < '2026-11-01' then 1 else 2 end half
      from lv join runs p on p.race_id = lv.race_id and p.horse_id = lv.top_rank_horse_id
              join runs f on f.race_id = lv.race_id and f.rn = 1),
seg as (select half, d, v, pw, pf, psp, fw, fsp from b cross join lateral (values
          ('tier', decision_tier), ('confidence', confidence_level), ('archetype', race_archetype), ('product', assigned_product),
          ('race_type', race_type),
          ('vp_band', case when vp >= 0.40 then '>=.40' when vp >= 0.30 then '.30-.40' when vp >= 0.20 then '.20-.30' else '<.20' end),
          ('field', case when field <= 7 then '<=7' when field <= 11 then '8-11' else '12+' end),
          ('pick_price', case when psp < 3 then '<3' when psp < 5 then '3-5' when psp < 8 then '5-8' when psp < 14 then '8-14' else '14+' end),
          ('pick_is_fav', pick_is_fav::text)) x(d, v) where v is not null)
select d, v,
  count(*) filter (where half = 1) n1,
  round(100.0 * sum(case when pw then psp - 1 else -1 end) filter (where half = 1) / nullif(count(*) filter (where half = 1), 0), 1) roi1,
  round(100.0 * sum(case when fw then fsp - 1 else -1 end) filter (where half = 1) / nullif(count(*) filter (where half = 1), 0), 1) fav_roi1,
  count(*) filter (where half = 2) n2,
  round(100.0 * sum(case when pw then psp - 1 else -1 end) filter (where half = 2) / nullif(count(*) filter (where half = 2), 0), 1) roi2,
  round(100.0 * sum(case when fw then fsp - 1 else -1 end) filter (where half = 2) / nullif(count(*) filter (where half = 2), 0), 1) fav_roi2,
  round(100.0 * avg(pw::int), 1) win_pct, round(100.0 * avg(pf::int), 1) frame_pct
from seg group by d, v
having count(*) filter (where half = 1) >= 80 and count(*) filter (where half = 2) >= 80) t
order by least(roi1, roi2) desc limit 16;

-- Q13. Does VELO agreeing with the market's favourite make the favourite more reliable?
-- (2026-12-23: agree n=957: favourite wins 42.5% in BOTH halves, top-3 79.2%, avg SP 2.49, ROI -5.2%;
--  disagree n=1,887: 30.6%, 64.7%, SP 3.20, -11.8%. The agreeing favourites are also shorter-priced, so most of the lift is
--  the market's own price information, not an independent VELO signal.)
with lv as (select distinct on (race_id) race_id, generated_at, top_rank_horse_id from velo_verdicts
            where generated_at >= '2026-09-01' and jsonb_typeof(full_analysis) = 'object' order by race_id, generated_at desc),
runs as (select race_id, horse_id, is_win, position_int, sp_dec, row_number() over (partition by race_id order by sp_dec) rn,
                count(*) over (partition by race_id) field from racing_horse_runs where sp_dec >= 1),
b as (select lv.race_id, (lv.top_rank_horse_id = f.horse_id) agree, f.is_win fw, (f.position_int between 1 and 3) ff, f.sp_dec fsp,
             case when lv.generated_at < '2026-11-01' then 1 else 2 end half
      from lv join runs f on f.race_id = lv.race_id and f.rn = 1
      where f.field >= 5 and f.race_id in (select race_id from runs group by race_id having count(*) filter (where is_win) = 1))
select agree, half, count(*) n, round(100.0*avg(fw::int),1) fav_win_pct, round(100.0*avg(ff::int),1) fav_frame_pct,
       round(avg(fsp),2) fav_avg_sp, round(100.0*sum(case when fw then fsp-1 else -1 end)/count(*),1) fav_roi_pct
from b group by rollup(agree, half) order by agree nulls last, half nulls last;

-- Q14. Surface study: live pick vs favourite on AW vs turf, Sep-Dec. Surface is DERIVED from the going text (standard/slow/fast = AW);
-- jump races were NOT separated (racing_horse_runs.race_type labels did not match), so "TURF FLAT" includes jumps. Exploratory.
-- (2026-12-23: AW 31.4% of 2,894 scored races: pick wins 20.9% vs favourite 35.5%, pick ROI -35.9% vs favourite -10.9%;
--  turf incl. jumps 68.6%: 25.2% vs 35.7%, -14.8% vs -9.3%.)
with lv as (select distinct on (race_id) race_id, top_rank_horse_id from velo_verdicts
            where generated_at >= '2026-09-01' and jsonb_typeof(full_analysis) = 'object' order by race_id, generated_at desc),
runs as (select race_id, horse_id, is_win, position_int, sp_dec, going, row_number() over (partition by race_id order by sp_dec) rn
         from racing_horse_runs where sp_dec >= 1),
b as (select p.is_win pw, (p.position_int between 1 and 3) pf, p.sp_dec psp, f.is_win fw, f.sp_dec fsp,
             case when lower(coalesce(p.going,'')) like '%standard%' or lower(coalesce(p.going,'')) ~ '^(slow|fast)' then 'AW' else 'TURF+JUMPS' end surf
      from lv join runs p on p.race_id = lv.race_id and p.horse_id = lv.top_rank_horse_id join runs f on f.race_id = lv.race_id and f.rn = 1)
select surf, count(*) races, round(100.0*avg(pw::int),1) pick_win, round(100.0*avg(fw::int),1) fav_win,
  round(100.0*sum(case when pw then psp-1 else -1 end)/count(*),1) pick_roi, round(100.0*sum(case when fw then fsp-1 else -1 end)/count(*),1) fav_roi
from b group by surf;

-- Q15/Q16. Paired price movement for ALL picks and for the OTHER runners in the same price band (not conditioned on winners).
-- movement = (price stored on the verdict) / (official SP) - 1. (2026-12-23: 2,596 picks, median +4.2%, 58.1% priced at or above SP;
-- picks +0% to +8% by band vs other runners -5% to -28%.) UNVERIFIED: same source and capture time for picks and other runners?
-- any model input later than the captured price? price actually obtainable? Do not call this CLV until those are checked.
with lv as (select distinct on (race_id) race_id, top_rank_horse_id, full_analysis from velo_verdicts
            where generated_at >= '2026-09-01' and jsonb_typeof(full_analysis) = 'object' order by race_id, generated_at desc),
preds as (select lv.race_id, p->>'horse_id' hid, (p->>'sp_dec')::numeric cap, (p->>'horse_id') = lv.top_rank_horse_id is_pick
          from lv, jsonb_array_elements(lv.full_analysis->'predictions') p),
j as (select preds.is_pick, preds.cap, r.sp_dec::numeric sp,
             case when preds.cap < 3 then '1 <3' when preds.cap < 5 then '2 3-5' when preds.cap < 8 then '3 5-8'
                  when preds.cap < 14 then '4 8-14' else '5 14+' end band
      from preds join racing_horse_runs r on r.race_id = preds.race_id and r.horse_id = preds.hid
      where preds.cap >= 1 and r.sp_dec >= 1)
select band, count(*) filter (where is_pick) picks,
  round((100.0*(percentile_cont(0.5) within group (order by (cap/sp-1)::float8) filter (where is_pick)))::numeric,1) pick_median_pct,
  count(*) filter (where not is_pick) other_runners,
  round((100.0*(percentile_cont(0.5) within group (order by (cap/sp-1)::float8) filter (where not is_pick)))::numeric,1) other_median_pct
from j group by band order by band;

-- Q17. Same-source price movement: FormFav best_win, first quote at/after the verdict vs last quote before the off.
-- Run in half-month windows (a two-month window times out). Exploratory: quote count not held constant.
-- (2026-12-23: picks 202 / 444 / 499, mean ln(p0/p1) -3.83% / -3.44% / -4.10%; other runners -9.8% / -10.0% / -11.0%.)
with v as materialized (select v.race_id, v.top_rank_horse_id pick, v.generated_at gen, ((r.date + r.time) at time zone 'Europe/London') off_at
  from velo_verdicts v join races r on r.race_id=v.race_id where v.generated_at>='2026-11-01' and v.generated_at<'2026-11-16' and jsonb_typeof(v.full_analysis)='object'),
k as materialized (select distinct provider_race_key key, off_time_utc off_at from formfav_factual_captures
  where off_time_utc>='2026-11-01' and off_time_utc<'2026-11-17' and split_part(provider_race_key,':',2) in ('gb','uk','ie','ire')),
h as materialized (select v.race_id, v.pick, v.gen, v.off_at, k.key, h.horse_id, regexp_replace(lower(regexp_replace(h.horse,'\([^)]*\)','','g')),'[^a-z0-9]','','g') nm
  from v join k on k.off_at=v.off_at join racing_horse_runs h on h.race_id=v.race_id where v.gen<v.off_at),
rk as materialized (select distinct race_id, key, gen, off_at from h),
s as materialized (select rk.race_id, a.* from rk cross join lateral (
  select horse_name, (array_agg(best_win::numeric order by captured_at) filter (where captured_at>=rk.gen))[1] p0,
    min(captured_at) filter (where captured_at>=rk.gen) t0, (array_agg(best_win::numeric order by captured_at desc))[1] p1, max(captured_at) t1
  from formfav_market_snapshots m where m.provider_race_key=rk.key and m.captured_at<rk.off_at and m.best_win>1 group by horse_name) a)
select h.horse_id=h.pick is_pick, count(*) n, round((100*avg(ln(p0/p1)))::numeric,2) mean_log_x100,
  round(100.0*avg((p0>p1)::int),1) beat_close_pct, round(100.0*avg((p0<p1)::int),1) lengthened_pct
from h join s on s.race_id=h.race_id and regexp_replace(lower(regexp_replace(s.horse_name,'\([^)]*\)','','g')),'[^a-z0-9]','','g')=h.nm
where s.t1>s.t0 group by 1 order by 1;
