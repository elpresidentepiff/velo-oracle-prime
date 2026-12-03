# SIDECAR STACK OPERATOR CARD — 2026-11-24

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
| STRONG_STACK_PLUS | VP≥0.30 + MDS>0.50 + IMP>0.40 | 3 |
| STRONG_STACK | VP≥0.30 + MDS>0.50 (no IMP) | 2 |
| VP30_IMPROVE | VP≥0.30 + IMP>0.40 (no MDS) | 1 |
| VP30_BASE | VP≥0.30 only (no MDS, no IMP) | 16 |
| SUPPRESS | Tier B + VP<0.30 | 1 |

**Total races scanned:** 33  
**VP30 selections:** 22

---

## A. ELITE STACK — Tier A + VP30 + MDS (4)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:38 | Lingfield (AW) | AWC Finals Day At Newcastle 26th Ma | **Green Spain** | A | 0.629 | 0.207 | 0.386 | 0.853 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 12:45 | Tramore | 2027 Annual Badge At Tramore Raceco | **Forty Fifty** | A | 0.519 | 0.432 | 0.674 | 0.946 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 17:30 | Wolverhampton (AW) | All Weather Championship Is Back EB | **Zajal** | A | 0.486 | 0.263 | 0.268 | 0.841 | TIER_A VP30 MDS_HIGH |
| 18:00 | Wolverhampton (AW) | All Weather Championship Is Back EB | **Haldon Fire** | A | 0.665 | 0.255 | 0.385 | 0.896 | TIER_A VP30 MDS_HIGH IMP_HIGH |

## B. STRONG STACK PLUS — VP30 + MDS + IMP (3)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:38 | Lingfield (AW) | AWC Finals Day At Newcastle 26th Ma | **Green Spain** | A | 0.629 | 0.207 | 0.386 | 0.853 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 12:45 | Tramore | 2027 Annual Badge At Tramore Raceco | **Forty Fifty** | A | 0.519 | 0.432 | 0.674 | 0.946 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 18:00 | Wolverhampton (AW) | All Weather Championship Is Back EB | **Haldon Fire** | A | 0.665 | 0.255 | 0.385 | 0.896 | TIER_A VP30 MDS_HIGH IMP_HIGH |

## C. STRONG STACK — VP30 + MDS (2)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 13:15 | Tramore | New Years Day Discount Tickets Onli | **Even Tho** | D | 0.303 | 0.210 | 0.077 | 0.258 | VP30 MDS_HIGH |
| 17:30 | Wolverhampton (AW) | All Weather Championship Is Back EB | **Zajal** | A | 0.486 | 0.263 | 0.268 | 0.841 | TIER_A VP30 MDS_HIGH |

## D. VP30 + IMPROVE — VP30 + IMP (no MDS) (1)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 17:00 | Wolverhampton (AW) | Midnite Ain't Your Grandad's Bookie | **Baandee** | A | 0.683 | 0.148 | 0.290 | 0.886 | TIER_A VP30 IMP_HIGH |

## E. VP30 BASE — VP30 only (16)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 11:38 | Lingfield (AW) | Midnite Ain't Your Grandad's Bookie | **Fair Dinkum** | A | 0.508 | 0.047 | 0.076 | 0.775 | TIER_A VP30 |
| 11:56 | Southwell | Join The Southwell Racecourse Corpo | **Bravethewaves** | A | 0.354 | 0.053 | 0.076 | 0.578 | TIER_A VP30 |
| 12:08 | Lingfield (AW) | AWC Season 14 Has Begun Nursery Han | **Alpha Legend** | A | 0.608 | 0.015 | 0.079 | 0.707 | TIER_A VP30 |
| 12:26 | Southwell | Dance Through The Decades Christmas | **Could Be You** | A | 0.396 | 0.042 | 0.071 | 0.665 | TIER_A VP30 |
| 13:08 | Lingfield (AW) | All-Weather Championship Is Back Nu | **Defiant Dream** | A | 0.517 | 0.036 | 0.065 | 0.679 | TIER_A VP30 |
| 13:26 | Southwell | Winter Ladies Night Saturday 28th N | **Made In Reugny** | B | 0.369 | 0.163 | 0.084 | 0.237 | VP30 |
| 13:38 | Lingfield (AW) | Midnite It's Actually Pretty Good M | **Shangri La** | A | 0.495 | 0.086 | 0.227 | 0.755 | TIER_A VP30 |
| 13:45 | Tramore | Book A Table For New Years Day Mare | **Clash Gold** | B | 0.341 | 0.035 | 0.096 | 0.466 | VP30 |
| 13:56 | Southwell | Festive Fixtures At Southwell Racec | **Nobody Told Me** | A | 0.468 | 0.062 | 0.103 | 0.678 | TIER_A VP30 |
| 14:38 | Lingfield (AW) | ARC All Weather Bonus Is Back Handi | **Sovereign Class** | A | 0.392 | 0.015 | 0.035 | 0.653 | TIER_A VP30 |
| 15:38 | Lingfield (AW) | AWC Trials Day - Lingfield 2nd Jan  | **Akrivos** | B | 0.382 | 0.010 | 0.034 | 0.288 | VP30 |
| 16:30 | Wolverhampton (AW) | Midnite It's Actually Pretty Good A | **Mehmar** | A | 0.454 | 0.037 | 0.031 | 0.721 | TIER_A VP30 |
| 18:30 | Wolverhampton (AW) | AWC Finals Day At Newcastle 26th Ma | **High Calibre** | A | 0.707 | 0.118 | 0.031 | 0.934 | TIER_A VP30 |
| 19:30 | Wolverhampton (AW) | AWC Season 14 Has Begun Fillies' Ha | **Enola Grey** | A | 0.398 | 0.016 | 0.069 | 0.654 | TIER_A VP30 |
| 20:00 | Wolverhampton (AW) | Midnite Built Different Handicap (G | **Midnight Rumble** | B | 0.368 | 0.013 | 0.078 | 0.400 | VP30 |
| 20:30 | Wolverhampton (AW) | Midnite A Next Generation Betting A | **Rye** | B | 0.441 | 0.086 | 0.128 | 0.846 | VP30 |

## F. SUPPRESS — Tier B + VP<0.30 (1)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 15:50 | Tramore | Irish Stallion Farms EBF Mares (Lad | **Shuil Solas** | B | 0.217 | 0.167 | 0.321 | 0.511 | IMP_HIGH |

---

**No scoring changes. No model changes. No SQPE changes. No router changes. No staking. No live execution. No Telegram betting alerts.**

*Generated: 2026-11-24T09:11:47.344705+00:00*

*OPERATOR VISIBILITY ONLY — These are sidecar stack signals. They do not change live scoring, do not trigger staking, and are not betting instructions.*