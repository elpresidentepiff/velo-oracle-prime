"""Market movement feature extraction from FormFav price histories.

Shadow only: attaches _market_movement to runner dict. Not fed into current model.
These are temporal signals — how price moved over time — distinct from MDS
(which is a static snapshot of rating vs implied prob).

Features:
  odds_contraction  — price shortened (open > close), averaged across bookmakers
  odds_expansion    — price drifted (close > open), averaged across bookmakers
  price_volatility  — std dev of all movement prices across bookmakers
  late_money_flag   — bool: contraction > threshold in final 30 min of captured movements
  bookmaker_count   — number of bookmakers with price data
  movement_count    — total movement ticks across all bookmakers
"""
import logging
import statistics
from datetime import datetime, timezone, timedelta

log = logging.getLogger(__name__)

_LATE_WINDOW_MINUTES = 30
_LATE_CONTRACTION_THRESHOLD = 0.10  # 10% price drop = late money


def extract_market_movement(runner: dict) -> dict:
    """Return movement features from runner['_formfav_prices']['market_payload'].

    Safe: returns zeroed dict if data is missing or malformed.
    """
    empty = {
        "odds_contraction": 0.0,
        "odds_expansion": 0.0,
        "price_volatility": 0.0,
        "late_money_flag": False,
        "bookmaker_count": 0,
        "movement_count": 0,
    }

    prices_data = runner.get("_formfav_prices")
    if not prices_data:
        return empty

    payload = prices_data.get("market_payload") or {}
    price_entries = payload.get("prices") or []
    if not price_entries:
        return empty

    contractions = []
    expansions = []
    all_prices = []
    late_flags = []

    for entry in price_entries:
        movements = entry.get("movements") or []
        if not movements:
            continue

        raw_prices = []
        raw_times = []
        for m in movements:
            try:
                p = float(m["price"])
                t = datetime.fromisoformat(str(m["at"]).replace("Z", "+00:00"))
                raw_prices.append(p)
                raw_times.append(t)
                all_prices.append(p)
            except (KeyError, TypeError, ValueError):
                continue

        if len(raw_prices) < 2:
            continue

        open_p = raw_prices[0]
        close_p = raw_prices[-1]

        if open_p > 0:
            pct_change = (close_p - open_p) / open_p
            if pct_change < 0:
                contractions.append(abs(pct_change))
                expansions.append(0.0)
            else:
                expansions.append(pct_change)
                contractions.append(0.0)

        # Late money: look at movements in the final 30 minutes
        if raw_times:
            last_t = raw_times[-1]
            cutoff = last_t - timedelta(minutes=_LATE_WINDOW_MINUTES)
            late_prices = [raw_prices[i] for i, t in enumerate(raw_times) if t >= cutoff]
            if len(late_prices) >= 2 and late_prices[0] > 0:
                late_pct = (late_prices[-1] - late_prices[0]) / late_prices[0]
                late_flags.append(late_pct < -_LATE_CONTRACTION_THRESHOLD)

    return {
        "odds_contraction":  round(sum(contractions) / len(contractions), 4) if contractions else 0.0,
        "odds_expansion":    round(sum(expansions) / len(expansions), 4) if expansions else 0.0,
        "price_volatility":  round(statistics.stdev(all_prices), 4) if len(all_prices) >= 2 else 0.0,
        "late_money_flag":   any(late_flags),
        "bookmaker_count":   len(price_entries),
        "movement_count":    len(all_prices),
    }


def attach_market_movement(runner: dict) -> None:
    """Attach _market_movement features to runner in-place."""
    runner["_market_movement"] = extract_market_movement(runner)
