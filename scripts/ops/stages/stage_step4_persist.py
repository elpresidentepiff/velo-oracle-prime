def run_step4_persist(scored: list, persistence_enabled: bool, commit_sha: str, _gate, _timer, persist_race_predictions) -> tuple[int, int, dict]:
    print("\nSTEP 4: Persist to velo_verdicts" if persistence_enabled else "\nSTEP 4: Dry run — no verdict writes")
    persist_ok = 0
    persist_fail = 0
    persist_map = {}

    for race, preds, tier, _reasons in scored:
        rid = race.get("race_id")
        if not persistence_enabled:
            persist_ok += 1
            persist_map[rid] = True
            continue
        success = persist_race_predictions(race, preds, decision_tier=tier, commit_sha=commit_sha)
        persist_map[rid] = success
        if success:
            persist_ok += 1
        else:
            persist_fail += 1
            print(f"  PERSIST FAIL: {rid} {race.get('course')}")

    label = "Verdicts" if persistence_enabled else "Simulated verdicts (not written)"
    print(f"  {label}: {persist_ok} OK / {persist_fail} FAIL / {len(scored)} total")
    _timer.mark("persist", races=persist_ok + persist_fail, runners=sum(len(p) for _, p, _, _ in scored))
    _gate("persist", "COMPLETED" if persist_ok > 0 else "PARTIAL" if persist_fail > 0 else "FAILED", races=persist_ok)
    return persist_ok, persist_fail, persist_map
