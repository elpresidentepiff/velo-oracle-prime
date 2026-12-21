"""Canonical scorecard fallback tests for ephemeral Railway EOD workers."""

from scripts.ops import run_multimodel_sigma as sigma


class _Response:
    def __init__(self, rows):
        self._rows = rows

    def raise_for_status(self):
        return None

    def json(self):
        return self._rows


def test_load_canonical_rank1_uses_exact_date_model_and_rank(monkeypatch):
    captured = {}

    def fake_get(url, *, params, headers, timeout):
        captured.update({"url": url, "params": params, "headers": headers, "timeout": timeout})
        return _Response(
            [
                {"race_id": "100", "horse": "Alpha", "score": 0.42},
                {"race_id": "101", "horse": "Beta", "score": 0.31},
            ]
        )

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "test-secret")
    monkeypatch.setattr(sigma.requests, "get", fake_get)

    rows = sigma._load_canonical_rank1("2026-11-02", "NEW_BUILD_LANE_A_MODEL")

    assert rows == {
        "100": {"horse": "Alpha", "prob": 0.42},
        "101": {"horse": "Beta", "prob": 0.31},
    }
    assert captured["params"] == {
        "select": "race_id,horse,score",
        "run_date": "eq.2026-11-02",
        "model_name": "eq.NEW_BUILD_LANE_A_MODEL",
        "rank": "eq.1",
    }
    assert captured["headers"]["apikey"] == "test-secret"


def test_load_canonical_rank1_without_credentials_is_empty(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    assert sigma._load_canonical_rank1("2026-11-02", "MODEL") == {}


def test_ledger_keeps_frozen_product_when_performance_is_not_verified(monkeypatch):
    from scripts.ops import build_canonical_model_scorecard as canonical

    monkeypatch.setattr(sigma, "_load_sigma", lambda _: [{
        "race_id": "100", "predicted": "Alpha", "assigned_product": "EW_CANDIDATE",
        "ew_outcome": "EW_MISS", "outcome": "MISS",
    }])
    for name in ("_load_rp_results", "_load_supabase_predictions", "_build_numeric_to_velo_map",
                 "_load_nb_scorecards", "_load_champion_scorecards", "_load_midprice_scorecards",
                 "_load_lane_c_scorecards"):
        monkeypatch.setattr(sigma, name, lambda _: {})
    monkeypatch.setattr(sigma, "_load_canonical_rank1", lambda *_: {})
    monkeypatch.setattr(canonical, "build_scorecard", lambda _: ([], {}))
    row, = sigma.run("2026-12-20")
    assert row["velo_assigned_product"] == "EW_CANDIDATE"
    assert row["velo_ew_outcome"] == ""
    assert row["velo_outcome"] == "NO_DATA"


def test_ew_audit_does_not_count_withheld_rows_as_misses():
    from scripts.ops.build_results_01_audit import _ew_place_rate_label, _section9_ew_candidate

    rows = [{"velo_assigned_product": "EW_CANDIDATE", "velo_ew_outcome": ""}]
    report = _section9_ew_candidate([], rows, {})
    assert report["n"] == report["unverified"] == 1
    assert report["evaluated"] == 0
    assert _ew_place_rate_label(report) == "unavailable"
    rows.append({"velo_assigned_product": "EW_CANDIDATE", "velo_ew_outcome": "EW_PLACE"})
    report = _section9_ew_candidate([], rows, {})
    assert report["n"] == 2 and report["evaluated"] == report["unverified"] == 1
    assert report["place_rate"] == 1.0
