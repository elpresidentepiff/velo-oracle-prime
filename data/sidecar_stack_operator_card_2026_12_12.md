# SIDECAR STACK OPERATOR CARD — 2026-12-12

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
| ELITE_STACK | Tier A + VP≥0.30 + MDS>0.50 | 6 |
| STRONG_STACK_PLUS | VP≥0.30 + MDS>0.50 + IMP>0.40 | 3 |
| STRONG_STACK | VP≥0.30 + MDS>0.50 (no IMP) | 3 |
| VP30_IMPROVE | VP≥0.30 + IMP>0.40 (no MDS) | 1 |
| VP30_BASE | VP≥0.30 only (no MDS, no IMP) | 21 |
| SUPPRESS | Tier B + VP<0.30 | 4 |

**Total races scanned:** 40  
**VP30 selections:** 28

---

## A. ELITE STACK — Tier A + VP30 + MDS (6)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:05 | Cheltenham | JCB Triumph Trial Juvenile Hurdle ( | **Television** | A | 0.600 | 0.361 | 0.199 | 0.887 | TIER_A VP30 MDS_HIGH |
| 12:47 | Lingfield | Stak Scaffold EBF "National Hunt" N | **Ferocimo** | A | 0.741 | 0.494 | 0.339 | 0.950 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 14:53 | Wolverhampton (AW) | All-Weather Championship Is Back EB | **Miss Deeds** | A | 0.555 | 0.299 | 0.240 | 0.852 | TIER_A VP30 MDS_HIGH |
| 15:45 | Newcastle (AW) | AW Trials Day - Lingfield 2nd Jan 2 | **Virtuous Star** | A | 0.785 | 0.298 | 0.261 | 0.848 | TIER_A VP30 MDS_HIGH |
| 16:45 | Newcastle (AW) | All-Weather Championship Is Back EB | **Rey De Vega** | A | 0.584 | 0.272 | 0.326 | 0.896 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 17:00 | Wolverhampton (AW) | AWC Finals Day At Newcastle 26th Ma | **Velvet Vega** | A | 0.745 | 0.833 | 0.466 | 0.999 | TIER_A VP30 MDS_HIGH IMP_HIGH |

## B. STRONG STACK PLUS — VP30 + MDS + IMP (3)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:47 | Lingfield | Stak Scaffold EBF "National Hunt" N | **Ferocimo** | A | 0.741 | 0.494 | 0.339 | 0.950 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 16:45 | Newcastle (AW) | All-Weather Championship Is Back EB | **Rey De Vega** | A | 0.584 | 0.272 | 0.326 | 0.896 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 17:00 | Wolverhampton (AW) | AWC Finals Day At Newcastle 26th Ma | **Velvet Vega** | A | 0.745 | 0.833 | 0.466 | 0.999 | TIER_A VP30 MDS_HIGH IMP_HIGH |

## C. STRONG STACK — VP30 + MDS (3)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:05 | Cheltenham | JCB Triumph Trial Juvenile Hurdle ( | **Television** | A | 0.600 | 0.361 | 0.199 | 0.887 | TIER_A VP30 MDS_HIGH |
| 14:53 | Wolverhampton (AW) | All-Weather Championship Is Back EB | **Miss Deeds** | A | 0.555 | 0.299 | 0.240 | 0.852 | TIER_A VP30 MDS_HIGH |
| 15:45 | Newcastle (AW) | AW Trials Day - Lingfield 2nd Jan 2 | **Virtuous Star** | A | 0.785 | 0.298 | 0.261 | 0.848 | TIER_A VP30 MDS_HIGH |

## D. VP30 + IMPROVE — VP30 + IMP (no MDS) (1)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:30 | Fairyhouse | Sign Up To GavinLynchRacing.com 3-Y | **Glen Echo** | A | 0.390 | 0.131 | 0.411 | 0.539 | TIER_A VP30 IMP_HIGH |

## E. VP30 BASE — VP30 only (21)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 11:40 | Lingfield | Sky Sports Racing Virgin 512 Condit | **Ronnies Reflection** | B | 0.309 | 0.053 | 0.014 | 0.458 | VP30 |
| 12:00 | Fairyhouse | Easter Festival Early Bird Rated No | **Port Authority** | B | 0.356 | 0.091 | 0.030 | 0.729 | VP30 |
| 12:40 | Cheltenham | Michael Eakins Senior Novices' Limi | **Call Me Legend** | A | 0.419 | 0.029 | 0.079 | 0.613 | TIER_A VP30 |
| 13:22 | Lingfield | Download The At The Races App Novic | **Winston's Oath** | B | 0.369 | 0.089 | 0.134 | 0.466 | VP30 |
| 13:50 | Cheltenham | Ceres Estates December Gold Cup Han | **Torneo** | C | 0.317 | 0.022 | 0.076 | 0.427 | VP30 |
| 13:57 | Lingfield | Tenerife Weather Forum Handicap Cha | **Icare Grandchamp** | A | 0.502 | 0.047 | 0.102 | 0.753 | TIER_A VP30 |
| 14:25 | Cheltenham | Read Meg Nicholls' Blog At betmgm.c | **We're Red And Blue** | A | 0.434 | 0.107 | 0.018 | 0.901 | TIER_A VP30 |
| 14:32 | Lingfield | Elevation Scaffold Group Handicap H | **Spike Jones** | B | 0.359 | 0.032 | 0.026 | 0.330 | VP30 |
| 15:00 | Cheltenham | Albert Bartlett Novices' Hurdle (Re | **Hitintheheadlines** | C | 0.369 | 0.056 | 0.016 | 0.380 | VP30 |
| 15:28 | Wolverhampton (AW) | Midnite It's Actually Pretty Good H | **Coilltedudeisback** | A | 0.599 | 0.076 | 0.080 | 0.963 | TIER_A VP30 |
| 16:00 | Wolverhampton (AW) | Midnite It's Actually Pretty Good H | **Port Noir** | A | 0.389 | 0.016 | 0.068 | 0.805 | TIER_A VP30 |
| 16:15 | Newcastle (AW) | ARC £1M Bonus Classified Selling St | **Time And Effort** | A | 0.490 | 0.050 | 0.033 | 0.591 | TIER_A VP30 |
| 16:30 | Wolverhampton (AW) | Midnite Built Different Handicap | **Colonnade** | B | 0.369 | 0.056 | 0.012 | 0.641 | VP30 |
| 17:15 | Newcastle (AW) | AWC Finals Day At Newcastle 26th Ma | **Lessay** | B | 0.364 | 0.019 | 0.012 | 0.444 | VP30 |
| 17:30 | Wolverhampton (AW) | AWC Season 14 Has Begun Handicap | **Lady Delila** | A | 0.411 | 0.011 | 0.077 | 0.885 | TIER_A VP30 |
| 17:45 | Newcastle (AW) | AWC Season 14 Has Begun Handicap | **Frankies Dream** | C | 0.450 | 0.130 | 0.037 | 0.979 | VP30 |
| 18:00 | Wolverhampton (AW) | AW Trials Day - Lingfield 2nd Jan 2 | **El Fox** | C | 0.338 | 0.051 | 0.012 | 0.644 | VP30 |
| 18:15 | Newcastle (AW) | Midnite Built Different Handicap | **Justmyluck** | B | 0.362 | 0.027 | 0.037 | 0.432 | VP30 |
| 18:30 | Wolverhampton (AW) | ARC All Weather Bonus Is Back Handi | **Akrivos** | A | 0.481 | 0.027 | 0.023 | 0.809 | TIER_A VP30 |
| 18:45 | Newcastle (AW) | Midnite: Built For 2026 Not 2006 Ha | **Diligent Resdev** | B | 0.415 | 0.018 | 0.020 | 0.441 | VP30 |
| 19:15 | Newcastle (AW) | AWC Finals Day At Newcastle "Hands  | **Ardaddy** | A | 0.516 | 0.015 | 0.077 | 0.805 | TIER_A VP30 |

## F. SUPPRESS — Tier B + VP<0.30 (4)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 11:30 | Fairyhouse | Irish Stallion Farms EBF Beginners  | **Arcadian Emperor** | B | 0.284 | 0.099 | 0.284 | 0.374 |  |
| 13:05 | Fairyhouse | William Hill Challenge Series Handi | **Fay Og** | B | 0.268 | 0.020 | 0.171 | 0.236 |  |
| 15:05 | Lingfield | Free Tips On attheraces.com Handica | **Monark Wood** | B | 0.295 | 0.024 | 0.035 | 0.384 |  |
| 15:22 | Fairyhouse | Irish Stallion Farms EBF 4-Y-O Fill | **Inner Bloom** | B | 0.280 | 0.128 | 0.370 | 0.482 | IMP_HIGH |

---

**No scoring changes. No model changes. No SQPE changes. No router changes. No staking. No live execution. No Telegram betting alerts.**

*Generated: 2026-12-12T10:23:29.202670+00:00*

*OPERATOR VISIBILITY ONLY — These are sidecar stack signals. They do not change live scoring, do not trigger staking, and are not betting instructions.*