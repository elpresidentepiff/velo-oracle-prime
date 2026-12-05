"""Regression coverage for dependency seams exposed by stage extraction.

These tests use only injected values and mocked HTTP; no pipeline execution or
external service access is permitted.
"""
from __future__ import annotations

import json

from scripts.ops.stages import helpers, stage_db


def test_stage_db_uses_injected_runner_read_context(monkeypatch):
    """Extracted RPDC reads must not fall back to detached empty globals."""

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps([{"horse_id": "h-1", "rpdc_tags": ["READY"]}]).encode()

    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["headers"] = dict(request.header_items())
        seen["timeout"] = timeout
        return Response()

    stage_db.configure_db_access(
        "https://example.supabase.co", "service-key", {"Authorization": "Bearer service-key"}
    )
    monkeypatch.setattr(stage_db.urllib.request, "urlopen", fake_urlopen)

    rows = stage_db._fetch_race_rpdc("race-1")

    assert rows == {"h-1": {"horse_id": "h-1", "rpdc_tags": ["READY"]}}
    assert seen["url"].endswith("/rest/v1/runner_release_candidates?race_id=eq.race-1")
    assert seen["timeout"] == 5
    assert seen["headers"]["Authorization"] == "Bearer service-key"


def test_bha_enrichment_uses_stage_input_not_helper_global_state():
    """Scoring-stage lookup inputs must produce BHA observability fields."""
    top = {"horse": "Example Horse"}
    helpers._attach_bha_or_diff(top, "Flat", {"example horse": {"flat": 4}})
    helpers._attach_bha_perf_trajectory(
        top,
        "Flat",
        {"example horse": [("T", 70), ("T", 80), ("T", 90)]},
    )

    assert top["bha_or_diff"] == 4
    assert top["bha_or_diff_flag"] == "RAISED"
    assert top["surf_traj_n"] == 3
    assert top["surf_traj_surface"] == "T"
