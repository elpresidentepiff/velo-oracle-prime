"""Decommissioned Racing API client.

The Racing API is permanently decommissioned for live use (see
``docs/current/ONE_TRUTH.md``). The original client module was removed but
``src.integrations.__init__`` and the legacy CLI still imported it, which made
``import src.integrations`` fail with ``ModuleNotFoundError``.

This module exists so the import graph stays intact and any attempt to use the
retired source fails loudly with the policy reason instead of an accidental
import error. It performs no network calls and has no fallback path.
"""

from __future__ import annotations

from typing import Any


_DECOMMISSIONED = (
    "The Racing API is decommissioned for live use. "
    "Use the Racing Post pipeline (RP_MERGED_CLEAN) instead. "
    "See docs/current/ONE_TRUTH.md."
)


class RacingClient:
    """Retired Racing API client. Instantiation always raises."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise RuntimeError(_DECOMMISSIONED)
