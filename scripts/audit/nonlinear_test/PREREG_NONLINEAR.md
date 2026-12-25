# Non-linear version of test 1. Written before any result (2026-12-25)
Same data, features, splits, stage 2, bets and pass mark as test 1 (market_add_test/PREREG.md).
Only stage 1 changes: LightGBM instead of the linear model, fit 2021-2022.
Inputs: each feature raw and relative to its race, plus field size, distance and class.
Settings fixed in advance, no tuning: binary objective, 800 rounds, rate 0.02, 31 leaves,
min 500 rows per leaf, feature and row fraction 0.8, L2 5, seed 1.
PRIMARY pass: beats Betfair SP on test log-likelihood (CI above 0) AND edge>0.05 bets at 5% commission > 0.
Secondary (cannot turn a fail into a pass): LightGBM starting from the industry SP probability,
fit 2021-2023, against calibrated industry SP alone on the test races (log-likelihood only).
The 2024-25 races have been looked at before, so even a pass is only a lead, to be proved on new races.
