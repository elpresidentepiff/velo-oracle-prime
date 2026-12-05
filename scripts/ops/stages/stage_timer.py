"""Extracted from run_prime_today.py by VELORIUM."""

import time


class _RuntimeTimer:
    """Lightweight stage timer. No scoring logic dependency."""

    def __init__(self) -> None:
        self._t0 = time.perf_counter()
        self._stages: list[dict] = []
        self._last = self._t0

    def mark(self, stage: str, races: int = 0, runners: int = 0, notes: str = "") -> float:
        now = time.perf_counter()
        dur = round(now - self._last, 4)
        self._stages.append(
            {"stage": stage, "duration_sec": dur, "races": races, "runners": runners, "notes": notes}
        )
        self._last = now
        return dur

    def elapsed(self) -> float:
        return round(time.perf_counter() - self._t0, 4)

    def to_dict(
        self,
        *,
        date: str,
        commit_sha: str,
        source: str,
        race_timings: list[dict],
        spotlight_total: int,
        pdf_intel_total: int,
    ) -> dict:
        return {
            "date": date,
            "commit_sha": commit_sha,
            "source": source,
            "total_runtime_sec": self.elapsed(),
            "spotlight_runners_parsed": spotlight_total,
            "pdf_intel_runners_attached": pdf_intel_total,
            "stages": self._stages,
            "race_timings": race_timings,
        }
