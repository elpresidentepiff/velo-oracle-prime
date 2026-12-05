"""
VELO PRIME Race-Day Execution
==============================
Canonical race-day chain using REAL PRIME scoring path.
Self-contained: fetches racecards from Racing API if local cache is absent.

Chain:
  RACECARDS (cache or API) -> NORMALIZE -> score_race_velo_prime -> persist_race_predictions -> TELEGRAM

Rules:
  - Raw payloads NEVER reach workers — normalize first, always
  - Supabase is system of record
  - Run is not complete unless all 3: generated + Telegram + Supabase
  - Cache is used when present; direct API fetch is the fallback
  - No shared filesystem required — safe for Railway cron

Usage:
    python scripts/run_prime_today.py [--date YYYY-MM-DD]

Railway cron command:
    python scripts/run_prime_today.py
"""

import os as _os
if not _os.environ.get('VELORIUM_ALLOW_SNAPSHOTS'):
    raise ImportError(
        f"Snapshot/archive file '{__file__}' was imported into a live Python process. "
        "This is a version-divergence hazard. If you need this file, copy it to scripts/ops/ first."
    )

import argparse
import base64
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

from app.core.runtime_env import (  # noqa: E402
    load_optional_env_file,
    resolve_runtime_environment,
    resolve_supabase_service_key,
    resolve_supabase_url,
    utc_now,
)
from runtime_truth_support import append_telegram_event, get_commit_sha  # noqa: E402

log = logging.getLogger("velo.run_prime")

from src.velo.racing_api_shadow_enrichment import (  # noqa: E402
    append_to_forward_ledger,
    compute_shadow_enrichment,
    load_enrichment_caches,
)

_ENRICHMENT_CACHES = None  # loaded once in _bootstrap_runtime
_SHADOW_LEDGER_PATH = ROOT / "data" / "racing_api_shadow_forward_ledger.csv"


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

TODAY = datetime.now().strftime("%Y_%m_%d")
TODAY_DISPLAY = datetime.now().strftime("%d %b %Y")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
_TG_DATE = ""
_TG_SERVICE = "velo-prime-scoring"
_TG_NOTIFY_ENABLED = True

CANONICAL_ENDPOINT = "https://velo-oracle-production.up.railway.app"

RACING_USER = os.getenv("RACING_API_USERNAME", "")
RACING_PASS = os.getenv("RACING_API_PASSWORD", "")
RACING_BASE = "https://api.theracingapi.com/v1"


# User-Agent required — Cloudflare blocks requests without it
def _racing_headers() -> dict[str, str]:
    racing_user = os.getenv("RACING_API_USERNAME", "")
    racing_pass = os.getenv("RACING_API_PASSWORD", "")
    return {
        "Authorization": "Basic " + base64.b64encode(f"{racing_user}:{racing_pass}".encode()).decode(),
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
    }


def _legacy_tg(text: str) -> bool:
    """Disable Telegram for containment."""
    print(f"[CONTAINMENT NO-OP] TG: {text[:60]}")
    return False


def tg(text: str, label: str = "generic") -> bool:
    preview = text.splitlines()[0] if text else ""
    sent = _legacy_tg(text)
    if _TG_DATE:
        append_telegram_event(
            date_str=_TG_DATE,
            service=_TG_SERVICE,
            event_type=label,
            sent=sent,
            notify_enabled=bool(TOKEN and CHAT_ID) and _TG_NOTIFY_ENABLED,
            message_preview=preview,
            error=None if sent else ("NO_TOKEN_OR_CHAT" if not TOKEN or not CHAT_ID else "SEND_FAILED"),
        )
    return sent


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


@dataclass
class PipelineRunOpenResult:
    run_id: str | None = None
    blocked_reason: str | None = None
    error: str | None = None


def _bootstrap_runtime(env_file: str | None = None, notify: bool = True) -> None:
    global TOKEN, CHAT_ID, RACING_USER, RACING_PASS, RACING_HEADERS, _SB_URL, _SB_KEY, _SB_HDRS, _ENRICHMENT_CACHES

    load_optional_env_file(env_file or ROOT / ".env")
    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN") if notify else ""
    CHAT_ID = os.getenv("TELEGRAM_CHAT_ID") if notify else ""
    RACING_USER = os.getenv("RACING_API_USERNAME", "")
    RACING_PASS = os.getenv("RACING_API_PASSWORD", "")
    RACING_HEADERS = {
        "Authorization": "Basic " + base64.b64encode(f"{RACING_USER}:{RACING_PASS}".encode()).decode(),
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
    }
    _SB_URL = resolve_supabase_url()
    _SB_KEY = resolve_supabase_service_key()
    if not _SB_URL or not _SB_KEY:
        print("  ⚠ Supabase credentials missing. Persistent truth will be SKIPPED.")
        print("  ⚠ Fallback: Use the Supabase Dashboard directly to verify historical records or run with --dry-run.")
    _SB_HDRS = {
        "apikey": _SB_KEY,
        "Authorization": f"Bearer {_SB_KEY}",
        "Accept": "application/json",
    }
    _ENRICHMENT_CACHES = load_enrichment_caches(_SB_URL, _SB_KEY)



from src.velo.racecard_loader import (
    load_racecards as _racecard_load,
    load_rp_merged_as_racecards as _load_rp_merged_as_racecards,
)
# ── HARNESS: source truth enforcement + observability writer (Phase 2) ─────────
from src.velo.source_truth_enforcer import (
    SourceTruthBlockError as _SourceTruthBlockError,
    SourceTruthDegradedWarning as _SourceTruthDegradedWarning,
    enforce_source_truth as _enforce_source_truth,
)
from write_velo_run_observability import (
    build_observability_packet as _build_obs_packet,
    write_observability_packet as _write_obs_packet,
)


def load_racecards(date_tag: str, date_str: str, source: str | None = None) -> tuple[list, str]:
    """Delegate to src.velo.racecard_loader.load_racecards with runtime constants."""
    races, src_label = _racecard_load(
        date_tag=date_tag,
        date_str=date_str,
        data_root=ROOT / "data",
        racing_base=RACING_BASE,
        racing_user=RACING_USER,
        racing_pass=RACING_PASS,
        source=source,
    )
    n_races = len(races)
    n_runners = sum(len(r.get("runners", [])) for r in races)
    if src_label == "rp_merged":
        print(f"  source: RP_MERGED ({n_races} races synthesised from local PDF data, {n_runners} runners)")
    elif src_label == "cache":
        print(f"  source: CACHE ({n_races} races)")
    return races, src_label



def _emit_daily_truth_packet(target_date: str, *, repair_local_archive: bool) -> None:
    """Best-effort daily truth packet emission after scoring completes."""
    try:
        from velo_daily_run_truth_watchdog import write_report

        report = write_report(target_date, repair_local_archive=repair_local_archive)
        print(f"  Daily truth packet: {Path(report['json_path']).name}")
    except Exception as exc:
        print(f"  Daily truth packet skipped: {exc}")


# ── Decision Synthesis Layer ──────────────────────────────────────────────────
# Tiers: A-STRIKE | B-PLAYABLE | C-WATCH | D-NO BET | X-CHAOS
#
# Rules (applied in order — first match wins):
#
# X-CHAOS  : prob < 0.10  (truly flat — model sees no leader)
#             OR  (gap < 0.015 AND place < 0.40)  (no separation + no place floor)
#             OR  (longshot > 0.35 AND sp_dec >= 10)  (SP-gated outsider pressure)
#             OR  macro_chaos_mode == True
#
#   NOTE: gap=0.000 alone does NOT trigger X if place >= 0.40.
#         That becomes D-NO BET or C-WATCH depending on prob/place.
#
# A-STRIKE : prob >= 0.32  AND  gap >= 0.08  AND  place >= 0.52
#             AND  conf != 'low'  AND  trap != 'high'
#
# B-PLAYABLE: prob >= 0.15  AND  gap >= 0.03  AND  conf != 'low'
#             AND  (place >= 0.45  OR  gap >= 0.08  OR  improve >= 0.18)
#
# C-WATCH  : (prob >= 0.13 AND gap >= 0.02)
#             OR  (place >= 0.55 AND prob >= 0.11)   ← each-way floor rescue
#
# D-NO BET : everything else (some signal but not enough edge to act)
#
# Secondary modifiers (added to reason stack, do not change tier):
#   market_deception_score > 0.55 → "possible overlay"
#   market_deception_score < 0.15 → "market aligned"
#   release_day_prob > 0.40       → "trainer release signal"
#   improvement_score > 0.18      → "form improvement signal"
#   favourite_trap_risk != normal → "favourite trap risk"
# ─────────────────────────────────────────────────────────────────────────────


def effective_confidence(prob: float) -> str:
    """
    Recompute confidence from the final normalized velo_prime_prob.
    Must stay in sync with the boundary used in synthesize_decision().
    This is the canonical post-normalization label — use this for storage
    and display, not the raw ensemble label.
    """
    if prob >= 0.45:
        return "high"
    if prob >= 0.15:
        return "normal"
    return "low"


TIER_LABELS = {
    "A": "A-STRIKE",
    "B": "B-PLAYABLE",
    "C": "C-WATCH",
    "D": "D-NO BET",
    "X": "X-CHAOS",
}

TIER_ACTIONS = {
    "A": "back win — primary selection",
    "B": "playable if price >= fair value — check market",
    "C": "watch price — each-way angle if generous",
    "D": "no bet — insufficient edge",
    "X": "pass — race shape unreliable",
}


def _apply_archetype(
    top: dict,
    preds: list[dict],
    tier: str,
    sec_prob: float,
) -> None:
    """
    Classify race archetype and store result on top dict.

    Runs after TIE v3 gate so it can see the final tier.
    Stores archetype fields directly on top so they persist with the verdict
    and appear in build_decision_card.
    """
    try:
        from src.intelligence.race_archetypes import RaceArchetypeClassifier

        prob = float(top.get("velo_prime_prob") or 0)
        separation = prob - float(sec_prob or 0)
        archetype = RaceArchetypeClassifier().classify(top, preds, tier, separation)
        top.update(archetype.to_dict())
    except Exception as e:
        import logging

        logging.getLogger("velo.run_prime").warning("Archetype classification failed: %s", e)


def _apply_tie_v3_gate(
    top: dict,
    tier: str,
    reasons: list[str],
    preds: list[dict],
) -> tuple[str, list[str]]:
    """
    Apply TIE v3 conviction gate after synthesize_decision().

    Signal counts are pre-computed in score_race_velo_prime() where live
    doctrine features (days_since_run, sp_rank, trainer_timing_score etc.)
    are available. This function applies the policy decisions now that
    current_tier is known.

    Upgrade path : top pick tie_gate_signal_count >= MIN_SIGNALS_FOR_UPGRADE
                   AND tier in (C, D) → promote to