"""FormFav price bridge — attaches live best_win/best_place and market_payload to runners.

Shadow only: data attached to runner dict as _formfav_prices. Not used in scoring.
"""
import logging
import re
from datetime import date

log = logging.getLogger(__name__)

_STRIP = re.compile(r"[^a-z0-9]")


def _norm(name: str) -> str:
    return _STRIP.sub("", (name or "").lower())


def load_formfav_prices(db, date_str: str | None = None) -> dict[str, dict]:
    """Load today's FormFav market snapshots keyed by normalised horse name.

    Returns {normalised_name: {best_win, best_place, shortest_win, market_payload, captured_at}}
    Latest capture per horse wins (ORDER BY captured_at DESC, dedup on first seen).
    """
    if not db:
        return {}

    race_date = date_str or date.today().isoformat()
    prices: dict[str, dict] = {}

    try:
        rows = (
            db.table("formfav_market_snapshots")
            .select("horse_name,best_win,best_place,shortest_win,market_payload,captured_at,provider_race_key")
            .gte("captured_at", f"{race_date}T00:00:00+00:00")
            .lt("captured_at", f"{race_date}T23:59:59+00:00")
            .order("captured_at", desc=True)
            .execute()
            .data
            or []
        )
        for row in rows:
            key = _norm(row.get("horse_name") or "")
            if not key or key in prices:
                continue
            prices[key] = {
                "best_win":       _safe_float(row.get("best_win")),
                "best_place":     _safe_float(row.get("best_place")),
                "shortest_win":   _safe_float(row.get("shortest_win")),
                "market_payload": row.get("market_payload") or {},
                "captured_at":    str(row.get("captured_at") or ""),
                "provider_race_key": row.get("provider_race_key") or "",
            }
        log.info("FormFav price bridge: loaded %d runners for %s", len(prices), race_date)
    except Exception as exc:
        log.warning("FormFav price bridge load failed (non-fatal): %s", exc)

    return prices


def attach_formfav_prices(runner: dict, prices_by_horse: dict[str, dict]) -> None:
    """Attach _formfav_prices to runner in-place. No-op if no match."""
    key = _norm(runner.get("horse") or runner.get("horse_name") or "")
    hit = prices_by_horse.get(key)
    if hit:
        runner["_formfav_prices"] = hit


def _safe_float(val) -> float | None:
    try:
        return float(val) if val is not None else None
    except (TypeError, ValueError):
        return None
