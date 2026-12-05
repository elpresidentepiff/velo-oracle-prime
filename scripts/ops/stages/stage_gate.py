"""Extracted from run_prime_today.py by VELORIUM."""

import logging
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class StageGate:
    stage: str
    status: str = "PENDING"  # COMPLETED | PARTIAL | FAILED | SKIPPED
    races: int = 0
    detail: str = ""


_stage_gates: dict[str, StageGate] = {}


def _gate(stage: str, status: str, races: int = 0, detail: str = "") -> StageGate:
    """Record a stage outcome. Call immediately after each pipeline stage."""
    g = StageGate(stage=stage, status=status, races=races, detail=detail)
    _stage_gates[stage] = g
    if status == "FAILED":
        log.error("Stage %s FAILED: %s", stage, detail or "no detail")
    elif status == "PARTIAL":
        log.warning("Stage %s PARTIAL: %s", stage, detail or "no detail")
    return g


def _require_gate(stage: str, min_races: int = 1) -> bool:
    """Return True if stage completed with enough races. Logs and returns False otherwise."""
    g = _stage_gates.get(stage)
    if g is None or g.status == "FAILED":
        log.error(
            "Pipeline halted: required stage %s not completed (status=%s)",
            stage, g.status if g else "MISSING",
        )
        return False
    if min_races > 0 and g.races < min_races:
        log.error(
            "Pipeline halted: stage %s returned %d races (min=%d)", stage, g.races, min_races
        )
        return False
    return True
