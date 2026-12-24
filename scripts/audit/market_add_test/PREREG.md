# Pre-registered before any result (2026-12-24)
Question: does a form model add information to the market price, out of sample?
Data: raceform. History for features from 2019. Evaluate GB+IRE races with one winner and every runner priced.
Features: known before the off only; anything from a finished race is used only from strictly earlier dates.
Stage 1 (form only): fit 2021-2022. Stage 2 (form + market): fit on 2023. Test: 2024-01-01 to 2025-07-05, once.
Primary market input and bet price: Betfair SP. Secondary: industry SP (log-likelihood only).
PASS needs both:
 1. test log-likelihood per race of form+market beats market-only (same calibration), 95% bootstrap CI above 0;
 2. flat 1-unit bets where p*(1+(BSP-1)*0.95)-1 > 0.05 return > 0 at 5% commission, 95% CI and bet count reported.
Other thresholds and 2% commission are reported as secondary and cannot turn a fail into a pass.

## Added after the primary result (EXPLORATORY; the 2024-25 races have now been looked at once)
Market = Betfair MORNINGWAP (runners with morning volume). Stage 2 fit 2023, scored 2024-25H1.
Bets: edge>0.05 at MORNINGWAP, 5% commission. Also report movement from the taken price to BSP.
