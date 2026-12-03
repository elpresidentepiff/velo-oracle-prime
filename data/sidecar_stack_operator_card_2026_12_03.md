# SIDECAR STACK OPERATOR CARD — 2026-12-03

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
| ELITE_STACK | Tier A + VP≥0.30 + MDS>0.50 | 9 |
| STRONG_STACK_PLUS | VP≥0.30 + MDS>0.50 + IMP>0.40 | 5 |
| STRONG_STACK | VP≥0.30 + MDS>0.50 (no IMP) | 6 |
| VP30_IMPROVE | VP≥0.30 + IMP>0.40 (no MDS) | 0 |
| VP30_BASE | VP≥0.30 only (no MDS, no IMP) | 21 |
| SUPPRESS | Tier B + VP<0.30 | 2 |

**Total races scanned:** 39  
**VP30 selections:** 32

---

## A. ELITE STACK — Tier A + VP30 + MDS (9)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:40 | Thurles | Irish Stallion Farms EBF Academy Hu | **Lakeshore** | A | 0.565 | 0.605 | 0.458 | 0.994 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 13:07 | Wincanton | McCreery Military Forces Amateur Jo | **Western Soldier** | A | 0.736 | 0.224 | 0.134 | 0.988 | TIER_A VP30 MDS_HIGH |
| 13:15 | Thurles | Thurles Maiden Hurdle | **Whisky Lads** | A | 0.590 | 0.272 | 0.407 | 0.940 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 13:24 | Leicester | Join Racing TV Today Mares' Novices | **Mythical Bird** | A | 0.842 | 0.477 | 0.084 | 0.914 | TIER_A VP30 MDS_HIGH |
| 13:42 | Wincanton | Team Forces EBF Junior "National Hu | **Our Wee Horse** | A | 0.719 | 0.549 | 0.455 | 0.960 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 14:17 | Wincanton | Weatherbys Stallion Book Handicap H | **Woodstock City** | A | 0.680 | 0.398 | 0.089 | 0.999 | TIER_A VP30 MDS_HIGH |
| 17:15 | Chelmsford (AW) | AW Championship Is Back EBF 'Confin | **Langdale Lass** | A | 0.537 | 0.216 | 0.325 | 0.886 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 18:00 | Southwell (AW) | AWC Finals Day At Newcastle 26th Ma | **Seddeeg** | A | 0.698 | 0.262 | 0.723 | 0.937 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 18:45 | Chelmsford (AW) | Midnite Built Different Handicap | **Baldomero** | A | 0.462 | 0.178 | 0.050 | 0.800 | TIER_A VP30 MDS_HIGH |

## B. STRONG STACK PLUS — VP30 + MDS + IMP (5)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:40 | Thurles | Irish Stallion Farms EBF Academy Hu | **Lakeshore** | A | 0.565 | 0.605 | 0.458 | 0.994 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 13:15 | Thurles | Thurles Maiden Hurdle | **Whisky Lads** | A | 0.590 | 0.272 | 0.407 | 0.940 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 13:42 | Wincanton | Team Forces EBF Junior "National Hu | **Our Wee Horse** | A | 0.719 | 0.549 | 0.455 | 0.960 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 17:15 | Chelmsford (AW) | AW Championship Is Back EBF 'Confin | **Langdale Lass** | A | 0.537 | 0.216 | 0.325 | 0.886 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 18:00 | Southwell (AW) | AWC Finals Day At Newcastle 26th Ma | **Seddeeg** | A | 0.698 | 0.262 | 0.723 | 0.937 | TIER_A VP30 MDS_HIGH IMP_HIGH |

## C. STRONG STACK — VP30 + MDS (6)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 13:07 | Wincanton | McCreery Military Forces Amateur Jo | **Western Soldier** | A | 0.736 | 0.224 | 0.134 | 0.988 | TIER_A VP30 MDS_HIGH |
| 13:24 | Leicester | Join Racing TV Today Mares' Novices | **Mythical Bird** | A | 0.842 | 0.477 | 0.084 | 0.914 | TIER_A VP30 MDS_HIGH |
| 14:17 | Wincanton | Weatherbys Stallion Book Handicap H | **Woodstock City** | A | 0.680 | 0.398 | 0.089 | 0.999 | TIER_A VP30 MDS_HIGH |
| 17:00 | Southwell (AW) | All-Weather Championship Is Back Ma | **Iris Olivia** | B | 0.298 | 0.185 | 0.209 | 0.951 | VP30 MDS_HIGH |
| 18:45 | Chelmsford (AW) | Midnite Built Different Handicap | **Baldomero** | A | 0.462 | 0.178 | 0.050 | 0.800 | TIER_A VP30 MDS_HIGH |
| 19:30 | Southwell (AW) | AW Trials Day - Lingfield 2nd Jan 2 | **Noozhaa** | C | 0.488 | 0.303 | 0.157 | 0.901 | VP30 MDS_HIGH |

## D. VP30 + IMPROVE — VP30 + IMP (no MDS) (0)

*No signals for this stack today.*

## E. VP30 BASE — VP30 only (21)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 11:30 | Thurles | Thurles Racecourse Beginners Chase | **Mode Avion** | A | 0.376 | 0.167 | 0.284 | 0.592 | TIER_A VP30 |
| 13:33 | Market Rasen | Laver Leisure Sunshine All Round Ha | **Lone Star** | A | 0.487 | 0.151 | 0.089 | 0.818 | TIER_A VP30 |
| 13:50 | Thurles | Book Your Christmas Party Here On D | **Rokanako** | B | 0.347 | 0.046 | 0.053 | 0.262 | VP30 |
| 13:59 | Leicester | Hi-Chrome Lift Services Handicap Hu | **Snapius** | A | 0.549 | 0.094 | 0.068 | 0.917 | TIER_A VP30 |
| 14:08 | Market Rasen | Irish Thoroughbred Marketing Handic | **Boys Of Wexford** | A | 0.365 | 0.025 | 0.084 | 0.552 | TIER_A VP30 |
| 14:34 | Leicester | Leicester Christmas Meeting 28th De | **Charles Morin** | A | 0.592 | 0.086 | 0.109 | 0.829 | TIER_A VP30 |
| 14:52 | Wincanton | Nigel Phillips Memorial Novices' Ha | **Giddyupadingdong** | A | 0.538 | 0.057 | 0.069 | 0.896 | TIER_A VP30 |
| 15:08 | Leicester | Next Meeting @leicesterraces Wednes | **Nobody Told Me** | C | 0.356 | 0.123 | 0.007 | 0.643 | VP30 |
| 15:16 | Market Rasen | Experience Irish Racing With ITM Op | **Lou Prince** | B | 0.359 | 0.122 | 0.050 | 0.515 | VP30 |
| 15:23 | Wincanton | Servicenow "National Hunt" Novices' | **Daring To Dream** | C | 0.385 | 0.050 | 0.074 | 0.926 | VP30 |
| 16:30 | Southwell (AW) | Midnite Built Different Handicap | **Popular Dream** | A | 0.555 | 0.013 | 0.074 | 0.737 | TIER_A VP30 |
| 16:45 | Chelmsford (AW) | Midnite A Next Generation Betting A | **Intervention** | A | 0.738 | 0.103 | 0.043 | 0.971 | TIER_A VP30 |
| 17:45 | Chelmsford (AW) | AW Trials Day - Lingfield 2nd Jan 2 | **Casablanca Dream** | B | 0.480 | 0.025 | 0.014 | 0.325 | VP30 |
| 18:15 | Chelmsford (AW) | British Stallion Studs EBF Fillies' | **Noble Light** | B | 0.462 | 0.162 | 0.127 | 0.637 | VP30 |
| 18:30 | Southwell (AW) | AWC Season 14 Has Begun Handicap (D | **Al Suil Eile** | A | 0.387 | 0.016 | 0.065 | 0.715 | TIER_A VP30 |
| 19:00 | Southwell (AW) | AWC Season 14 Has Begun Handicap (D | **Have You A Minute** | A | 0.604 | 0.022 | 0.055 | 0.799 | TIER_A VP30 |
| 19:15 | Chelmsford (AW) | AWC Season 14 Has Begun Handicap | **Port Road** | A | 0.626 | 0.022 | 0.078 | 0.717 | TIER_A VP30 |
| 19:45 | Chelmsford (AW) | AWC Finals Day At Newcastle 26th Ma | **Blue Samuna** | A | 0.927 | 0.097 | 0.096 | 0.998 | TIER_A VP30 |
| 20:00 | Southwell (AW) | Midnite:Built For 2026 Not 2006 Han | **My Mate Mackley** | B | 0.322 | 0.013 | 0.035 | 0.453 | VP30 |
| 20:15 | Chelmsford (AW) | Make The Move To Midnite Handicap ( | **Oppenheimer** | A | 0.556 | 0.074 | 0.023 | 0.976 | TIER_A VP30 |
| 20:30 | Southwell (AW) | Midnite Its Actually Pretty Good Ha | **Our Planet** | A | 0.691 | 0.128 | 0.071 | 0.908 | TIER_A VP30 |

## F. SUPPRESS — Tier B + VP<0.30 (2)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 14:25 | Thurles | Thurles Novice Handicap Hurdle | **Atlantic Wonder** | B | 0.281 | 0.024 | 0.107 | 0.417 |  |
| 15:00 | Thurles | www.thurlesraces.ie Maiden Hurdle | **Caprison** | B | 0.283 | 0.207 | 0.333 | 0.334 | MDS_HIGH IMP_HIGH |

---

**No scoring changes. No model changes. No SQPE changes. No router changes. No staking. No live execution. No Telegram betting alerts.**

*Generated: 2026-12-03T19:03:56.919083+00:00*

*OPERATOR VISIBILITY ONLY — These are sidecar stack signals. They do not change live scoring, do not trigger staking, and are not betting instructions.*