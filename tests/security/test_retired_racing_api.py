"""Tests for the retired Racing API containment."""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GATE = REPO_ROOT / "scripts" / "security" / "check_retired_dependencies.sh"


def test_no_production_racing_api_imports() -> None:
    result = subprocess.run(
        ["bash", str(GATE)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_mutation_monitor_fails_closed() -> None:
    from workers.mutation_monitor import check_for_mutations

    try:
        check_for_mutations()
    except RuntimeError as exc:
        assert "decommissioned" in str(exc).lower()
    else:  # pragma: no cover - defensive
        raise AssertionError("mutation monitor must fail closed")


def test_data_pipeline_extraction_fails_closed() -> None:
    from src.data.data_pipeline import DataPipeline

    try:
        DataPipeline.extract_racing_api_data(object(), "2026-01-01")
    except RuntimeError as exc:
        assert "decommissioned" in str(exc).lower()
    else:  # pragma: no cover - defensive
        raise AssertionError("retired extraction path must fail closed")
