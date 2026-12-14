from app.services import horse_history_live as live


def test_one_failed_name_does_not_drop_other_history(monkeypatch):
    def get(table, params):
        if table == "racing_horse_runs":
            return []
        if "Bennyworth" in params["or"]:
            raise TimeoutError("test unavailable history")
        return [{"horse": "Example (IRE)", "date": "2026-10-01"}]

    monkeypatch.setattr(live, "_get", get)
    monkeypatch.setattr(live.time, "sleep", lambda _: None)
    history, failures = live.fetch_history(["Bennyworth", "Example"])
    assert failures == {live.normalise_name("Bennyworth"): {"raceform"}}
    assert history["horse"].tolist() == ["Example (IRE)"]
