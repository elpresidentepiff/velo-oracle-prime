"""Legacy Racing API client alias (decommissioned).

Kept only for import compatibility with ``src.integrations.__init__`` and old
call sites. The Racing API is retired for live use; see
``src/integrations/racing_client.py`` and ``docs/current/ONE_TRUTH.md``.
"""

from __future__ import annotations

from .racing_client import RacingClient


class RacingAPIClient(RacingClient):
    """Legacy name for the retired client; instantiation raises by design."""
