# SIDECAR STACK OPERATOR CARD — 2026-11-26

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
| ELITE_STACK | Tier A + VP≥0.30 + MDS>0.50 | 5 |
| STRONG_STACK_PLUS | VP≥0.30 + MDS>0.50 + IMP>0.40 | 2 |
| STRONG_STACK | VP≥0.30 + MDS>0.50 (no IMP) | 4 |
| VP30_IMPROVE | VP≥0.30 + IMP>0.40 (no MDS) | 2 |
| VP30_BASE | VP≥0.30 only (no MDS, no IMP) | 16 |
| SUPPRESS | Tier B + VP<0.30 | 1 |

**Total races scanned:** 35  
**VP30 selections:** 24

---

## A. ELITE STACK — Tier A + VP30 + MDS (5)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 11:54 | Market Rasen | PricedUp Bet "National Hunt" Novice | **Cooltobecareless** | A | 0.762 | 0.503 | 0.449 | 0.997 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 13:04 | Market Rasen | PricedUp Boosted Prices Daily Bud B | **Kala Conti** | A | 0.619 | 0.335 | 0.059 | 0.911 | TIER_A VP30 MDS_HIGH |
| 14:22 | Lingfield | Follow @attheraces On X Novices' Li | **Laughing John** | A | 0.745 | 0.225 | 0.098 | 0.769 | TIER_A VP30 MDS_HIGH |
| 15:15 | Taunton | Christmas Sparkle Charity Raceday 1 | **French Fancy** | A | 0.507 | 0.226 | 0.193 | 0.784 | TIER_A VP30 MDS_HIGH |
| 19:00 | Chelmsford (AW) | Darley EBF Novice Stakes (GBB Race) | **Force Of Light** | A | 0.494 | 0.293 | 0.152 | 0.763 | TIER_A VP30 MDS_HIGH |

## B. STRONG STACK PLUS — VP30 + MDS + IMP (2)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 11:54 | Market Rasen | PricedUp Bet "National Hunt" Novice | **Cooltobecareless** | A | 0.762 | 0.503 | 0.449 | 0.997 | TIER_A VP30 MDS_HIGH IMP_HIGH |
| 14:57 | Lingfield | Get Raceday Ready Novices' Hurdle ( | **Forthfactor** | B | 0.485 | 0.615 | 0.588 | 0.995 | VP30 MDS_HIGH IMP_HIGH |

## C. STRONG STACK — VP30 + MDS (4)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 13:04 | Market Rasen | PricedUp Boosted Prices Daily Bud B | **Kala Conti** | A | 0.619 | 0.335 | 0.059 | 0.911 | TIER_A VP30 MDS_HIGH |
| 14:22 | Lingfield | Follow @attheraces On X Novices' Li | **Laughing John** | A | 0.745 | 0.225 | 0.098 | 0.769 | TIER_A VP30 MDS_HIGH |
| 15:15 | Taunton | Christmas Sparkle Charity Raceday 1 | **French Fancy** | A | 0.507 | 0.226 | 0.193 | 0.784 | TIER_A VP30 MDS_HIGH |
| 19:00 | Chelmsford (AW) | Darley EBF Novice Stakes (GBB Race) | **Force Of Light** | A | 0.494 | 0.293 | 0.152 | 0.763 | TIER_A VP30 MDS_HIGH |

## D. VP30 + IMPROVE — VP30 + IMP (no MDS) (2)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 14:31 | Thurles | Irish Stallion Farms EBF Mares Maid | **Divaboriva** | A | 0.464 | 0.163 | 0.447 | 0.842 | TIER_A VP30 IMP_HIGH |
| 15:06 | Thurles | Racing Here Again On 3rd December M | **Red Seagull** | A | 0.420 | 0.101 | 0.340 | 0.560 | TIER_A VP30 IMP_HIGH |

## E. VP30 BASE — VP30 only (16)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:20 | Taunton | Remembering Hendrix "National Hunt" | **Theybouncewell** | B | 0.420 | 0.084 | 0.035 | 0.612 | VP30 |
| 12:37 | Lingfield | Sky Sports Racing Virgin 512 Condit | **Bright Legend** | C | 0.298 | 0.028 | 0.013 | 0.275 | VP30 |
| 12:55 | Taunton | Denise Smith Memorial Novices' Limi | **Anothermanicmonday** | B | 0.325 | 0.095 | 0.098 | 0.477 | VP30 |
| 13:12 | Lingfield | Tips For Every Race At raceday-read | **Ballybay** | A | 0.554 | 0.089 | 0.121 | 0.991 | TIER_A VP30 |
| 13:30 | Taunton | Stag Environmental Handicap Hurdle | **Taritino** | A | 0.372 | 0.040 | 0.076 | 0.615 | TIER_A VP30 |
| 13:39 | Market Rasen | Aubrey Bealby ABH Tipster Champion  | **Lunar Ocean** | A | 0.431 | 0.060 | 0.100 | 0.704 | TIER_A VP30 |
| 13:56 | Thurles | Horse And Jockey 3-Y-O Maiden Hurdl | **Neria** | A | 0.373 | 0.131 | 0.176 | 0.525 | TIER_A VP30 |
| 14:14 | Market Rasen | PricedUp Boosts And Bog Handicap Hu | **Frisky Whiskey** | B | 0.394 | 0.035 | 0.018 | 0.257 | VP30 |
| 14:40 | Taunton | Mike Trickey & Geoff White Memorial | **Lord Cauvelliere** | A | 0.762 | 0.109 | 0.081 | 0.945 | TIER_A VP30 |
| 15:24 | Market Rasen | PricedUp Now With Best Odds Open Na | **Monjeu De Chaillac** | B | 0.320 | 0.131 | 0.084 | 0.175 | VP30 |
| 15:32 | Lingfield | Follow @attheraces On Instagram Han | **Rip Wheeler** | C | 0.393 | 0.141 | 0.093 | 0.760 | VP30 |
| 17:00 | Chelmsford (AW) | Midnite Built Different Handicap (D | **Mehmar** | B | 0.595 | 0.048 | 0.025 | 0.499 | VP30 |
| 17:30 | Chelmsford (AW) | Midnite Built Different Handicap (D | **Henry Tudor** | B | 0.479 | 0.015 | 0.034 | 0.424 | VP30 |
| 18:30 | Chelmsford (AW) | AWC Finals Day At Newcastle 26th Ma | **Coxy's Star** | A | 0.654 | 0.065 | 0.041 | 0.893 | TIER_A VP30 |
| 19:30 | Chelmsford (AW) | AWC Season 14 Has Begun Handicap | **Rovinia** | B | 0.343 | 0.010 | 0.013 | 0.258 | VP30 |
| 20:30 | Chelmsford (AW) | Midnite Ain't Your Grandad's Bookie | **Super Hit** | A | 0.460 | 0.016 | 0.073 | 0.545 | TIER_A VP30 |

## F. SUPPRESS — Tier B + VP<0.30 (1)

| Time | Course | Race | Horse | Tier | VP | MDS | IMP | PlaceP | Badges |
|---|---|---|---|---|---:|---:|---:|---:|---|
| 12:11 | Thurles | William Hill Challenge Series Handi | **Everystep Oftheway** | B | 0.253 | 0.016 | 0.026 | 0.301 |  |

---

**No scoring changes. No model changes. No SQPE changes. No router changes. No staking. No live execution. No Telegram betting alerts.**

*Generated: 2026-11-26T13:17:24.805348+00:00*

*OPERATOR VISIBILITY ONLY — These are sidecar stack signals. They do not change live scoring, do not trigger staking, and are not betting instructions.*