"""Operator holds: don't replay affected EOD dates before an isolated review."""

# These nights may have already applied incorrect non-runner training events.
# Releasing the dates is a separate operator decision, not part of deployment.
HELD_EOD_DATES = frozenset({"2026-12-13", "2026-12-14", "2026-12-17"})
