"""The preflight must report READY only when the real gate (formfav_readiness.evaluate) says so."""
from __future__ import annotations

from datetime import UTC, datetime

from scripts.ops import formfav_readiness as ready
from scripts.ops import racing_day_preflight as pre

NOW = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)


class _Client:
    def __init__(self, meetings):
        self._meetings = meetings

    def meetings(self, date, timezone="UTC"):
        return {"meetings": self._meetings}


def test_provider_counts_uk_ire_and_abandoned_separately() -> None:
    client = _Client(
        [
            {"country": "GB", "track": "Kempton"},
            {"country": "ie", "track": "Leopardstown", "abandoned": True},
            {"country": "fr", "track": "Deauville"},
        ]
    )
    assert pre.provider_uk_ire(client, "2026-12-26") == {
        "provider_total": 3,
        "uk_ire_meetings": 1,
        "uk_ire_abandoned": 1,
    }


def _status(listed, stats, evaluate=ready.evaluate):
    return pre.date_status(
        "2026-12-26", provider=lambda d: listed, stored=lambda d: stats, evaluate=evaluate, now=NOW
    )


def test_no_uk_ire_in_the_provider_feed_is_not_called_ready() -> None:
    out = _status({"provider_total": 3, "uk_ire_meetings": 0, "uk_ire_abandoned": 0}, {"races": 0})
    assert out["status"] == pre.PROVIDER_LISTS_NO_UK_IRE


def test_listed_but_not_stored_is_not_enriched() -> None:
    stats = {"date": "2026-12-26", "races": 0}
    out = _status({"provider_total": 20, "uk_ire_meetings": 11, "uk_ire_abandoned": 0}, stats)
    assert out["status"] == pre.NOT_ENRICHED
    assert out["failures"] and "only 0 FormFav races stored" in out["failures"][0]


def test_ready_only_when_the_real_gate_returns_no_failures() -> None:
    stats = {
        "date": "2026-12-26", "races": 10, "races_with_form": 10, "races_with_predictions": 0,
        "runners": 100, "scratched": 0, "runners_with_stats": 100,
        "newest_form_update": "2026-12-25T17:30:00+00:00", "worker_heartbeat": "2026-12-25T17:55:00+00:00",
    }
    listed = {"provider_total": 20, "uk_ire_meetings": 11, "uk_ire_abandoned": 0}
    assert _status(listed, stats)["status"] == pre.READY
    stale = {**stats, "worker_heartbeat": "2026-12-25T16:00:00+00:00"}
    assert _status(listed, stale)["status"] == pre.NOT_ENRICHED  # worker silent for 2 h
    thin = {**stats, "races_with_form": 9}
    assert _status(listed, thin)["status"] == pre.NOT_ENRICHED  # form on 90% of races is not enough


def test_a_provider_outage_is_never_read_as_no_racing() -> None:
    def boom(_date):
        raise RuntimeError("HTTP 503")

    out = pre.date_status("2026-12-26", provider=boom, stored=lambda d: {}, evaluate=ready.evaluate, now=NOW)
    assert out["status"] == pre.PROVIDER_ERROR
