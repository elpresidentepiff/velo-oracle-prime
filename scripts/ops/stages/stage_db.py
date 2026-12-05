"""Extracted from run_prime_today.py by VELORIUM."""

import json
import logging
import urllib.request

log = logging.getLogger(__name__)

_SB_URL: str = ''
_SB_KEY: str = ''
_SB_HDRS: dict = {}


def configure_db_access(sb_url: str, sb_key: str, sb_headers: dict) -> None:
    """Inject the read-only connection context owned by the runner.

    The scoring stage owns no credentials.  This explicit setup preserves the
    runner's existing configuration while ensuring the extracted DB helpers do
    not silently operate against their empty module defaults.
    """
    global _SB_URL, _SB_KEY, _SB_HDRS, _DAY_RPDC_NAME_MAP
    _SB_URL = sb_url
    _SB_KEY = sb_key
    _SB_HDRS = dict(sb_headers)
    _DAY_RPDC_NAME_MAP = None


def sb_get(path: str) -> list[dict]:
    """Helper to fetch from Supabase."""
    if not _SB_URL or not _SB_KEY:
        return []
    url = f"{_SB_URL}/rest/v1{path}"
    req = urllib.request.Request(url, headers=_SB_HDRS)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        log.warning("sb_get failed for %s: %s", path, e)
        return []


def _fetch_race_rpdc(race_id: str) -> dict[str, dict]:
    """Fetch RPDC data for all runners in a race."""
    rows = sb_get(f"/runner_release_candidates?race_id=eq.{race_id}")
    if not rows:
        log.warning("RPDC zero-runner warning: No candidates found for race_id=%s", race_id)
    return {r["horse_id"]: r for r in rows}


# Day-level RPDC name-fallback map — loaded once per run, only when an exact
# race_id join comes back empty (the June 9 synthetic-ID bypass pattern).
# Deterministic unique-name matching only; ambiguity attaches nothing.
_DAY_RPDC_NAME_MAP: dict | None = None


def _get_day_rpdc_name_map(date_str: str) -> dict:
    global _DAY_RPDC_NAME_MAP
    if _DAY_RPDC_NAME_MAP is None:
        from src.velo.rpdc_attach import build_name_map

        rows = sb_get(f"/runner_release_candidates?run_date=eq.{date_str}&select=*")
        _DAY_RPDC_NAME_MAP = build_name_map(rows or [])
        log.warning(
            "RPDC name-fallback map loaded for %s: %d unique names "
            "(exact race_id join returned nothing — synthetic-ID card suspected)",
            date_str,
            len(_DAY_RPDC_NAME_MAP),
        )
    return _DAY_RPDC_NAME_MAP


def _resolve_persistence_modes(args) -> dict:
    """Resolve verdict/snapshot/Telegram enablement from CLI args (SIGMA-28B).

    Pure function — no I/O, no Supabase, no side effects. Exists so the
    interaction between --dry-run, --verdicts-only, and --no-runner-snapshots
    can be tested without running the pipeline.

    Precedence: --dry-run always wins and disables everything, regardless of
    any other flag. Otherwise --verdicts-only disables runner snapshots and
    Telegram while leaving verdict persistence enabled — the safety valve that
    lets a proof mission write exactly one velo_verdicts row without also
    writing runner_prediction_snapshots. --no-runner-snapshots disables only
    the snapshot write on its own. Default (no flags): unchanged from
    pre-SIGMA-28B behaviour — verdict persistence, runner snapshots, and
    Telegram all enabled.
    """
    dry_run = bool(getattr(args, "dry_run", False))
    verdicts_only = bool(getattr(args, "verdicts_only", False))
    no_runner_snapshots = bool(getattr(args, "no_runner_snapshots", False))
    no_notify = bool(getattr(args, "no_notify", False))

    if dry_run:
        return {
            "persistence_enabled": False,
            "verdict_persistence_enabled": False,
            "runner_snapshots_enabled": False,
            "telegram_enabled": False,
            "mode_label": "DRY_RUN",
        }

    persistence_enabled = True
    runner_snapshots_enabled = not no_runner_snapshots and not verdicts_only
    telegram_enabled = not no_notify and not verdicts_only

    return {
        "persistence_enabled": persistence_enabled,
        "verdict_persistence_enabled": persistence_enabled,
        "runner_snapshots_enabled": runner_snapshots_enabled,
        "telegram_enabled": telegram_enabled,
        "mode_label": "VERDICTS_ONLY" if verdicts_only else "STANDARD",
    }
