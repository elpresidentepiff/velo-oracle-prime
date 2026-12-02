"""Retired pre-race mutation monitor.

The original worker imported ``workers.racing_api_fetcher``, a module that no
longer exists, and depended on the permanently decommissioned Racing API. It
is kept as an explicit fail-closed entry point so any old scheduler or manual
call fails loudly instead of silently doing nothing.

Use the Racing Post pipeline (RP_MERGED_CLEAN) for pre-race racecard truth.
"""

from __future__ import annotations

_RETIRED_MESSAGE = (
    "The Racing API is decommissioned for live use. "
    "The mutation monitor cannot run against it. "
    "Use the Racing Post pipeline (RP_MERGED_CLEAN). "
    "See docs/current/ONE_TRUTH.md."
)


def check_for_mutations() -> None:
    """Fail closed: this worker has no supported data source."""
    raise RuntimeError(_RETIRED_MESSAGE)


if __name__ == "__main__":
    check_for_mutations()
