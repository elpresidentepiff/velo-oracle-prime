"""Extracted from run_prime_today.py by VELORIUM."""

from dataclasses import dataclass, field


@dataclass
class RunPrimeOptions:
    date: str | None = None
    dry_run: bool = False
    notify: bool = True
    env_file: str | None = None


@dataclass
class RunPrimeResult:
    status: str
    exit_code: int
    date_str: str
    racecard_source: str = "unknown"
    races_fetched: int = 0
    races_normalized: int = 0
    races_scored: int = 0
    persist_ok: int = 0
    persist_fail: int = 0
    score_errors: int = 0
    notifications_enabled: bool = True
    persistence_enabled: bool = True
