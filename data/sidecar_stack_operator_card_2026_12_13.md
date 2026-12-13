# SIDECAR STACK OPERATOR CARD — 2026-12-13

```
STATUS:             OPERATOR_VISIBILITY_ONLY
SCORING_CHANGES:    NO
MODEL_CHANGES:      NO
SQPE_CHANGES:       NO
ROUTER_CHANGES:     NO
STAKING:            NO
LIVE_EXECUTION:     NO
TELEGRAM_ALERTS:    NO
PURPOSE:            Sidecar stack operator intelligence panel
```

---

## THRESHOLDS

| Threshold | Value | Source |
|---|---:|---|
| VP30 (velo_prime_prob >=) | 0.30 | place_signal_classifier.py |
| MDS_HIGH (market_deception_score >) | 0.17 | place_signal_classifier.py |
| IMPROVE_HIGH (improvement_score >) | 0.29 | place_signal_classifier.py |

---

## STACK SUMMARY

| Stack | Definition | Count |
|---|---|---:|
| ELITE_STACK | Tier A + VP≥0.30 + MDS>0.50 | 4 |
| STRONG_STACK_PLUS | VP≥0.30 + MDS>0.50 + IMP>0.40 | 0 |
| STRONG_STACK | VP≥0.30 + MDS>0.50 (no IMP) | 4 |
| VP30_IMPROVE | VP≥0.30 + IMP>0.40 (no MDS) | 0 |
| VP30_BASE | VP≥0.30 only (no MDS, no IMP) | 13 |
| SUPPRESS | Tier B + VP<0.30 | 6 |

**Total races scanned:** 27  
**VP30 selections:** 17

---

## A. ELITE STACK — Tier A + VP30 + MDS (4)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:02 | Carlisle | PricedUp Bet Novices' Hurdle (Go No | **Rattlin Home** | A | 0.442 | 0.372 | 0.252 | 0.795 | TIER_A VP30 MDS_HIGH |
| 13:18 | Wincanton | Chiropractic Heigh Pain, Neigh Gain | **Graceful Glance** | A | 0.407 | 0.253 | 0.246 | 0.982 | TIER_A VP30 MDS_HIGH |
| 13:25 | Southwell | New Years Family Race Day Mares' Ma | **Sapphos Word** | A | 0.545 | 0.298 | 0.214 | 0.719 | TIER_A VP30 MDS_HIGH |
| 15:01 | Wincanton | PricedUp Bet Mares' Handicap Hurdle | **That Is Blue** | A | 0.568 | 0.196 | 0.062 | 0.984 | TIER_A VP30 MDS_HIGH |

## B. STRONG STACK PLUS — VP30 + MDS + IMP (0)

*No signals for this stack today.*

## C. STRONG STACK — VP30 + MDS (4)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:02 | Carlisle | PricedUp Bet Novices' Hurdle (Go No | **Rattlin Home** | A | 0.442 | 0.372 | 0.252 | 0.795 | TIER_A VP30 MDS_HIGH |
| 13:18 | Wincanton | Chiropractic Heigh Pain, Neigh Gain | **Graceful Glance** | A | 0.407 | 0.253 | 0.246 | 0.982 | TIER_A VP30 MDS_HIGH |
| 13:25 | Southwell | New Years Family Race Day Mares' Ma | **Sapphos Word** | A | 0.545 | 0.298 | 0.214 | 0.719 | TIER_A VP30 MDS_HIGH |
| 15:01 | Wincanton | PricedUp Bet Mares' Handicap Hurdle | **That Is Blue** | A | 0.568 | 0.196 | 0.062 | 0.984 | TIER_A VP30 MDS_HIGH |

## D. VP30 + IMPROVE — VP30 + IMP (no MDS) (0)

*No signals for this stack today.*

## E. VP30 BASE — VP30 only (13)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 11:55 | Southwell | Merry Christmas From Southwell Race | **It's A Breeze** | B | 0.347 | 0.047 | 0.012 | 0.510 | VP30 |
| 12:10 | Navan | Irish Stallion Farms EBF Handicap H | **Papagei** | B | 0.322 | 0.017 | 0.074 | 0.430 | VP30 |
| 12:25 | Southwell | Festive Fixtures At Southwell Racec | **Voleur De Terres** | B | 0.360 | 0.082 | 0.071 | 0.937 | VP30 |
| 12:32 | Carlisle | PricedUp Now With Best Odds Guarant | **Kings Champion** | C | 0.305 | 0.052 | 0.012 | 0.617 | VP30 |
| 12:48 | Wincanton | High Sheriff Novices' Hurdle (GBB R | **Premiere Ligne** | A | 0.420 | 0.123 | 0.030 | 0.560 | TIER_A VP30 |
| 13:33 | Carlisle | John Budden Memorial Handicap Chase | **Cuzco Du Mathan** | A | 0.605 | 0.039 | 0.100 | 0.803 | TIER_A VP30 |
| 13:51 | Wincanton | Thatchers Gold Handicap Hurdle | **Taritino** | B | 0.306 | 0.033 | 0.059 | 0.442 | VP30 |
| 13:59 | Southwell | Book The Bistro In Sherwoods Restau | **Mc'flo** | A | 0.378 | 0.050 | 0.118 | 0.758 | TIER_A VP30 |
| 14:26 | Wincanton | South West Tyres Bruton Cup Handica | **Secret Sniper** | C | 0.375 | 0.048 | 0.012 | 0.343 | VP30 |
| 14:52 | Navan | Irish Stallion Farms EBF Handicap C | **Leni's Law** | B | 0.319 | 0.015 | 0.077 | 0.379 | VP30 |
| 15:09 | Southwell | Golf And Gallop At Southwell Golf C | **Getaway With You** | B | 0.361 | 0.019 | 0.093 | 0.383 | VP30 |
| 15:27 | Navan | Irish Stallion Farms EBF Future Cha | **Ealu** | A | 0.556 | 0.150 | 0.132 | 0.648 | TIER_A VP30 |
| 15:36 | Wincanton | PricedUp Now With Best Odds Guarant | **Watchoutitscookie** | A | 0.733 | 0.078 | 0.100 | 0.988 | TIER_A VP30 |

## F. SUPPRESS — Tier B + VP<0.30 (6)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:40 | Navan | Irish Stallion Farms EBF Handicap H | **Coolboy Christy** | B | 0.173 | 0.005 | 0.074 | 0.229 |  |
| 13:10 | Navan | Irish Stallion Farms EBF Handicap H | **Spellacy's Cross** | B | 0.285 | 0.027 | 0.083 | 0.468 |  |
| 14:08 | Carlisle | PricedUp Boosted Prices Daily Handi | **Knockeranna Rose** | B | 0.293 | 0.025 | 0.077 | 0.649 |  |
| 14:17 | Navan | Irish Stallion Farms EBF Handicap C | **Prince Palace** | B | 0.251 | 0.019 | 0.096 | 0.405 |  |
| 14:34 | Southwell | Southwell Racecourse Hospitality An | **Smart Bucks** | B | 0.260 | 0.033 | 0.023 | 0.568 |  |
| 15:18 | Carlisle | Merry Christmas Mares' Open Nationa | **Jezebel Eyes** | B | 0.273 | 0.134 | 0.084 | 0.151 |  |

---

**No scoring changes. No model changes. No SQPE changes. No router changes. No staking. No live execution. No Telegram betting alerts.**

*Generated: 2026-12-13T07:45:52.808219+00:00*

*OPERATOR VISIBILITY ONLY — These are sidecar stack signals. They do not change live scoring, do not trigger staking, and are not betting instructions.*