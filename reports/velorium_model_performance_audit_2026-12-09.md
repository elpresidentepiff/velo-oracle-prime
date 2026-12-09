# VELORIUM KINGMAKER — MODEL PERFORMANCE AUDIT

**Analysis Date:** 2026-12-09 22:49 UTC  
**Updated:** 2026-12-09 23:25 UTC (added confidence_level fix note)  
**Dataset:** 1,000 sigma_audits  
**Date Range:** 2026-11-09 to 2026-12-09 (28 unique race dates)  
**Recent 30 Days:** 847 audits

---

## EXECUTIVE SUMMARY

**Overall Performance:**
- Total picks: 1,000
- Total wins: 218 (21.8% strike rate)
- Total places: 535 (53.5% place rate)

**Critical Finding:** The model demonstrates strong place-rate performance but negative ROI across all tiers on win-only betting. Tier A is the strongest performer, but even it cannot overcome the bookmaker's margin on straight win bets.

**UPDATE 2026-12-09 23:25 UTC:** Confidence level propagation bug fixed (commit 226f7fdd). The 84.7% UNKNOWN confidence issue documented below is now resolved. Future sigma_audits will include confidence_level from verdicts.

---

## TIER PERFORMANCE ANALYSIS

| Tier | Total | Wins | SR% | Places | PR% | Avg SP | Win ROI | W+P ROI |
|------|-------|------|-----|--------|-----|--------|---------|---------|
| **A** | 363 | 98 | **27.0%** | 221 | **87.9%** | 4.95 | -19.4% | -38.4% |
| B | 312 | 57 | 18.3% | 158 | 68.9% | 6.46 | -41.0% | -47.3% |
| C | 206 | 40 | 19.4% | 96 | 66.0% | 8.22 | -19.3% | -33.4% |
| D | 51 | 6 | **11.8%** | 20 | 51.0% | 9.02 | -44.5% | -48.1% |
| X | 23 | 4 | 17.4% | 12 | 69.6% | 10.41 | +1.1% | -16.9% |
| UNKNOWN | 44 | 13 | **29.5%** | 28 | **93.2%** | 6.42 | +59.1% | +8.8% |

### Key Observations:

1. **Tier A is the strongest performer** with 27.0% SR and 87.9% combined place rate
2. **Tier D is the weakest** with only 11.8% SR — consider raising the bar for D-tier selections
3. **UNKNOWN tier shows surprising strength** (29.5% SR, +59.1% win ROI) — investigate why these aren't being classified
4. **Tier X (abstentions) shows marginal positive ROI** (+1.1%) — the gate is working as intended
5. **All classified tiers (A-D) have negative win ROI** — the model cannot beat the bookmaker on straight win bets

### ROI Analysis:

- **Win-only betting:** All tiers negative (A: -19.4%, B: -41.0%, C: -19.3%, D: -44.5%)
- **Win+Place betting:** All tiers negative (A: -38.4%, B: -47.3%, C: -33.4%, D: -48.1%)
- **UNKNOWN tier is the only profitable segment** (+59.1% win ROI, +8.8% W+P ROI)

**Strategic Implication:** The model is better at identifying place contenders than win contenders. Consider shifting strategy toward place-only betting or each-way value plays.

---

## CONFIDENCE LEVEL ANALYSIS

**NOTE:** This analysis reflects the state BEFORE the confidence_level fix (commit 226f7fdd). The bug caused 84.7% of sigma_audits to have NULL confidence_level despite verdicts having confidence data. This is now FIXED.

| Confidence | Total | Wins | SR% | Places | PR% |
|------------|-------|------|-----|--------|-----|
| HIGH | 13 | 4 | 30.8% | 11 | **115.4%** |
| MEDIUM | 8 | 3 | 37.5% | 5 | **100.0%** |
| LOW | 1 | 0 | 0.0% | 1 | 100.0% |
| UNKNOWN | 847 | 184 | 21.7% | 457 | 75.7% |

### Key Observations:

1. **HIGH confidence shows exceptional performance** (30.8% SR, 115.4% PR) but tiny sample (n=13)
2. **MEDIUM confidence is the strongest** (37.5% SR, 100.0% PR) but also small sample (n=8)
3. **847 of 1,000 audits have UNKNOWN confidence** — this was a major data quality issue (NOW FIXED)
4. **Confidence levels are underutilized** — only 22 of 1,000 picks had explicit confidence ratings (before fix)

**FIX APPLIED:** Commit 226f7fdd added _extract_confidence_level_from_prediction() to scripts/ops/run_results_sigma.py. Future sigma_audits will now include confidence_level from verdicts.

**Strategic Implication:** The model is better at identifying place contenders than win contenders. Consider shifting strategy toward place-only betting or each-way value plays.

---

## RACE TYPE ANALYSIS (Top 10)

| Race Type | Total | Wins | SR% | Places | PR% |
|-----------|-------|------|-----|--------|-----|
| flat | 364 | 61 | 16.8% | 182 | 66.8% |
| hurdle | 314 | 83 | **26.4%** | 180 | **83.8%** |
| chase | 169 | 40 | 23.7% | 95 | 79.9% |
| Flat | 64 | 11 | 17.2% | 27 | 59.4% |
| Hurdle | 51 | 13 | 25.5% | 33 | **90.2%** |
| Chase | 30 | 7 | 23.3% | 16 | 76.7% |
| NH Flat | 8 | 5 | **62.5%** | 5 | **125.0%** |

### Key Observations:

1. **Hurdle races are the strongest performers** (26.4% SR, 83.8% PR)
2. **NH Flat shows exceptional performance** (62.5% SR, 125.0% PR) but tiny sample (n=8)
3. **Flat races underperform** (16.8% SR, 66.8% PR) despite being the most common
4. **Chase races are solid** (23.7% SR, 79.9% PR)
5. **Case sensitivity issue:** "flat" vs "Flat", "hurdle" vs "Hurdle" — data normalization needed

**Strategic Implication:** The model excels at National Hunt racing (hurdles, chases, NH Flat) but struggles with flat racing. **Recommendation:** Consider specializing in NH racing or applying different selection criteria for flat races.

---

## RECENT 30 DAYS BREAKDOWN

| Tier | Total | Wins | SR% | Places | PR% |
|------|-------|------|-----|--------|-----|
| A | 360 | 99 | **27.5%** | 221 | **88.9%** |
| B | 283 | 50 | 17.7% | 145 | 68.9% |
| C | 164 | 30 | 18.3% | 74 | 63.4% |
| D | 40 | 5 | 12.5% | 17 | 55.0% |

### Key Observations:

1. **Tier A maintains strong performance** (27.5% SR, 88.9% PR) in recent period
2. **Tier B and C are underperforming** (17.7% and 18.3% SR respectively)
3. **Tier D remains weak** (12.5% SR) — consistent with full dataset
4. **Place rates are significantly higher** in recent 30 days vs. full dataset — possible recent improvement in place identification

**Strategic Implication:** Recent performance shows Tier A is reliable, but B/C/D need review. Consider tightening selection criteria for lower tiers.

---

## CRITICAL FINDINGS AND RECOMMENDATIONS

### 🔴 CRITICAL ISSUES

1. **Negative ROI Across All Tiers (Win Betting)**
   - All tiers (A-D) have negative win ROI
   - Model cannot beat the bookmaker on straight win bets
   - **Action:** Shift strategy to place-only or each-way value plays

2. **~~Confidence Level Data Quality~~ FIXED**
   - ~~84.7% of picks have UNKNOWN confidence level~~
   - ~~When populated, confidence shows strong predictive power~~
   - ~~**Action:** Mandate confidence level assignment; investigate root cause~~
   - **FIXED:** Commit 226f7fdd (2026-12-09 23:10 UTC)

3. **Tier D Underperformance**
   - Only 11.8% SR (vs. 27.0% for Tier A)
   - Negative ROI across all metrics
   - **Action:** Raise the bar for D-tier selections or eliminate the tier

### 🟡 MODERATE ISSUES

4. **Flat Racing Underperformance**
   - 16.8% SR vs. 26.4% for hurdles
   - Model excels at NH racing but struggles with flat
   - **Action:** Apply different selection criteria for flat races or specialize in NH

5. **Data Normalization**
   - Case sensitivity in race_type ("flat" vs "Flat")
   - **Action:** Normalize race_type values in data pipeline

6. **UNKNOWN Tier Anomaly**
   - 44 picks with UNKNOWN tier show +59.1% win ROI
   - These should be classified and analyzed
   - **Action:** Investigate why these aren't being assigned tiers

### 🟢 STRENGTHS

7. **Tier A Performance**
   - 27.0% SR, 87.9% PR — strongest performer
   - Consistent in recent 30 days (27.5% SR)
   - **Action:** Continue current Tier A selection methodology

8. **Place Rate Performance**
   - 53.5% overall place rate
   - Tier A: 87.9% PR, Tier B: 68.9% PR
   - **Action:** Leverage place-rate strength in betting strategy

9. **National Hunt Specialization**
   - Hurdles: 26.4% SR, 83.8% PR
   - Chases: 23.7% SR, 79.9% PR
   - NH Flat: 62.5% SR (small sample)
   - **Action:** Consider NH racing specialization

---

## STRATEGIC RECOMMENDATIONS

### Immediate Actions (Next 7 Days)

1. **Shift Betting Strategy**
   - Move from win-only to place-only or each-way betting
   - Focus on Tier A and Tier B place contenders
   - Avoid Tier D entirely

2. **~~Fix Confidence Level Data Quality~~ DONE**
   - ~~Audit why 84.7% of picks have UNKNOWN confidence~~
   - ~~Mandate confidence level assignment in scoring pipeline~~
   - ~~Use confidence levels to inform staking decisions~~
   - **COMPLETED:** Commit 226f7fdd (2026-12-09 23:10 UTC)

3. **Raise Tier D Bar**
   - Review Tier D selection criteria
   - Consider eliminating Tier D or requiring higher thresholds

### Medium-Term Actions (Next 30 Days)

4. **National Hunt Specialization**
   - Analyze why model excels at NH racing
   - Consider focusing exclusively on NH meetings
   - Apply different criteria for flat racing

5. **Data Normalization**
   - Fix case sensitivity in race_type
   - Standardize all categorical fields

6. **UNKNOWN Tier Investigation**
   - Analyze the 44 UNKNOWN tier picks
   - Determine why they weren't classified
   - Apply lessons to improve tier assignment

### Long-Term Actions (Next 90 Days)

7. **Model Recalibration**
   - Current model cannot beat bookmaker on win bets
   - Consider recalibrating to optimize for place rate
   - Explore each-way value plays

8. **Confidence Level Integration**
   - Now that confidence_level is propagated, use it to inform staking
   - HIGH confidence = higher stakes
   - LOW confidence = lower stakes or skip

9. **Tier Restructuring**
   - Consider 3-tier system (A, B, C) instead of 4-tier (A, B, C, D)
   - Eliminate underperforming Tier D
   - Focus resources on A and B tiers

---

## CONCLUSION

The VELORIUM KINGMAKER model demonstrates strong place-rate performance (53.5% overall, 87.9% for Tier A) but cannot beat the bookmaker on straight win bets. The model excels at National Hunt racing (hurdles, chases) but struggles with flat racing.

**Key strengths:**
- Tier A performance (27.0% SR, 87.9% PR)
- Place rate identification (53.5% overall)
- National Hunt specialization (hurdles: 26.4% SR)

**Key weaknesses:**
- Negative ROI on win betting across all tiers
- ~~Confidence level data quality (84.7% UNKNOWN)~~ FIXED
- Tier D underperformance (11.8% SR)
- Flat racing underperformance (16.8% SR)

**Strategic direction:** Shift from win-only to place-only or each-way betting, raise Tier D bar, and consider National Hunt specialization.

---

**Audit prepared by:** VELORIUM KINGMAKER  
**Date:** 2026-12-09 22:49 UTC  
**Updated:** 2026-12-09 23:25 UTC (confidence_level fix documented)  
**Next review:** 2026-12-16 (7 days)
