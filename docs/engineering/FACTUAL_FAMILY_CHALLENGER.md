# Factual family challenger (offline, paper only)

Use the frozen Rich Context runner packets and the official Racing Post result
universe. Join on exact race date, RP race ID and RP horse ID. Freeze the
chronological cutoffs before inspecting results. Never recreate an earlier
packet with current data, choose packets by performance, or use a provider's
probability, selection or rank.

Export one JSONL row per runner for a nominated frozen snapshot of each race,
copying the packet's race date, IDs, timestamps, safety flags, eligibility and
`feature_families`. Add the authoritative `off_time_utc` and original frozen
`expected_runners` from the race and field manifest. Add
`result_source: "racing_post_verified"`, `settled_starter` and boolean `won`
only from verified official settlement. Preserve nonstarters in the export
with `settled_starter: false` so the evaluator rejects the race rather than
shrinking its denominator. Exclude dead heats, partial/unresolved results,
ambiguous joins and any race with unverifiable pre-off timestamps.

Run with `PYTHONPATH=. python scripts/research/evaluate_factual_family_challenger.py EXPORT --train-through YYYY-MM-DD --holdout-from YYYY-MM-DD`.
This is an offline check, not a race-day deployment. It uses the same accepted
holdout races for frozen Prime, a refitted Prime-only control, each single
family and the combined challenger. It reports family coverage, race log loss,
race Brier and unambiguous top-one wins. Missing values have explicit
indicators; an available zero is not missing. It requires 500 complete train
races and 50 complete holdout races before fit, with the same minima for
actual pre-off evidence in each family being tested. The recent-start variant
counts only races with a non-empty FormFav recent-start packet, not races with
canonical history alone. These floors are not promotion criteria. No
predictions, weights or learning events are written.
