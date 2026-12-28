# Each-way test. Written before any result (2026-12-25)
Question: do standard place terms make some each-way bets at starting price profitable?
No form model. Inputs: industry SP, field size (ran), handicap or not (race name).
Data: raceform, GB+IRE, 2021-01-01 to 2025-07-05, one winner, finishing positions, every runner priced.
Terms (standard, no extra places, no best-odds): 2-4 runners win only (excluded);
5-7: 1/4 odds, 2 places; 8+: 1/5, 3 places; handicap 12-15: 1/4, 3 places; handicap 16+: 1/4, 4 places.
Bet: 0.5 unit win + 0.5 unit place at SP. Dead heats in a paying place reduce the place part pro rata.
Maths: win probability from SP with a power correction; place probability from discounted Harville.
Both fitted on 2021-2023 only. Test: 2024-01-01 to 2025-07-05.
PRIMARY: bet every runner whose expected value > 0. PASS needs test ROI > 0, 95% CI (by race day) above 0, n >= 200.
Secondary (cannot turn a fail into a pass): thresholds 0.02/0.05/0.10; all-1/5 terms; a plain table by
race type, field size and price rank, cells chosen on 2021-23 and checked on 2024-25.
Caveat fixed in advance: the final SP is not known when the bet is struck.
