# VÉLØ Course Master
Generated: 2026-12-11T09:28:13.608555Z

- Date: 2026-12-11
- Status: `COURSE_MASTER_PAPER_ONLY`
- Racing API used: `False`
- Ruleset: `COURSE_MASTER_V1_SIGMA_PLUS_DEEP_AGENT`

## Today
- Courses: 6
- Races: 47
- Action counts: {"COURSE_NEUTRAL": 4, "COURSE_SUPPORT": 1, "COURSE_WARNING": 1}

| Course | Races | Action | Score | Confidence | Sigma | Deep ROI | Deep N | Warnings |
|---|---:|---|---:|---|---|---:|---:|---|
| Bangor-on-Dee | 8 | COURSE_NEUTRAL | 0 | LOW | n/a n=0 | n/a | 0 | - |
| Cheltenham | 7 | COURSE_NEUTRAL | 0 | LOW | n/a n=0 | n/a | 0 | - |
| Doncaster | 7 | COURSE_WARNING | -1 | HIGH | OK n=26 | -0.5642 | 19 | DEEP_DRAIN_ROI_-0.564_N19 |
| Dundalk (AW) | 7 | COURSE_NEUTRAL | 0 | LOW | n/a n=0 | n/a | 0 | - |
| Meydan | 10 | COURSE_NEUTRAL | 0 | LOW | n/a n=0 | n/a | 0 | - |
| Southwell (AW) | 8 | COURSE_SUPPORT | 1 | MEDIUM | DOING_WELL n=15 | 1.0717 | 6 | - |

## Law
- Course Master is paper-only context.
- It can boost confidence or warn/suppress a review, but it cannot change VP, model score, router, staking, or execution.
- No course becomes a hard ban until sample size and forward evidence justify it.
