#!/usr/bin/env python3
"""
build_race_attribution.py — Post-race attribution engine.

For each settled race on a given date, explains why the winner won across
five dimensions: speed (RPR), OR edge, weight edge, running style, VELO score.

Writes: data/attribution/YYYY-MM-DD_attribution.json

Usage:
    PYTHONPATH=. venv/bin/python scripts/ops/build_race_attribution.py
    PYTHONPATH=. venv/bin/python scripts/ops/build_race_attribution.py --date 2026-12-12
    PYTHONPATH=. venv/bin/python scripts/ops/build_race_attribution.py --date 2026-12-12 --model sqpe_v17
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent.parent / ".env")
except ImportError:
    pass

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "data" / "attribution"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _load_verdicts_race_signals(date_str: str) -> dict[str, dict]:
    """Load handicap_class / pace_scenario_flag per race_id from verdicts file."""
    fname = ROOT / "data" / f"velo_prime_verdicts_{date_str.replace('-', '_')}.json"
    if not fname.exists():
        return {}
    try:
        rows = json.loads(fname.read_text())
        out: dict[str, dict] = {}
        for row in rows:
            rid = str(row.get("race_id", ""))
            if rid and rid not in out:
                top = row.get("top") or {}
                out[rid] = {
                    "handicap_class":        top.get("handicap_class"),
                    "pace_scenario_flag":     top.get("pace_scenario_flag"),
                    "handicap_intent_score":  top.get("handicap_intent_score"),
                }
        return out
    except Exception:
        return {}

# ── in_running_comment keyword sets ─────────────────────────────────────────
# Priority (highest first): CLOSER > STRICT_FRONT > PROMINENT > MIDFIELD > FRONT
# "led Xf out" means horse tracked and hit the front late — that's PROMINENT, not FRONT.
# "held up" / "rear" language beats any "led" mention (held up, led 2f out = CLOSER).

import re as _re
_LED_LATE = _re.compile(r'\bled \d')   # led 1f out, led 2f out, etc.

_CLOSER_KW     = ("held up", "towards rear", "rear of field", "rear of",
                  "came from behind", "came from rear", "in rear")
_STRICT_FRONT_KW = ("made all", "set pace", "led all", "led throughout",
                    "never headed", "early leader")
_PROMINENT_KW  = ("prominent", "close up", "tracked", "chased",
                  "disputed lead", "disputed", "2nd", "3rd")
_MIDFIELD_KW   = ("midfield", "mid-division", "settled mid")


def _parse_style(irc: str | None) -> str:
    if not irc:
        return "UNKNOWN"
    t = irc.lower()
    # CLOSER beats everything — "held up ... led 2f out" is a closer
    if any(k in t for k in _CLOSER_KW):
        return "CLOSER"
    # Strict front-runner markers
    if any(k in t for k in _STRICT_FRONT_KW):
        return "FRONT"
    # "led Xf out" = took lead only late → prominent
    if _LED_LATE.search(t):
        return "PROMINENT"
    # Tracking/close-up language
    if any(k in t for k in _PROMINENT_KW):
        return "PROMINENT"
    if any(k in t for k in _MIDFIELD_KW):
        return "MIDFIELD"
    # Bare "led" or "led after" with no qualifier = genuine front-runner
    if "led" in t:
        return "FRONT"
    return "UNKNOWN"


def _rank_asc(pairs: list[tuple]) -> dict:
    """Rank (horse_id, value) ascending — rank 1 = smallest value."""
    valid = [(hid, v) for hid, v in pairs if v is not None]
    if not valid:
        return {}
    return {hid: i + 1 for i, (hid, _) in enumerate(sorted(valid, key=lambda x: x[1]))}


def _rank_desc(pairs: list[tuple]) -> dict:
    """Rank (horse_id, value) descending — rank 1 = largest value."""
    valid = [(hid, v) for hid, v in pairs if v is not None]
    if not valid:
        return {}
    return {hid: i + 1 for i, (hid, _) in enumerate(sorted(valid, key=lambda x: x[1], reverse=True))}


def _avg(vals: list) -> float | None:
    nums = [v for v in vals if v is not None]
    return round(sum(nums) / len(nums), 1) if nums else None


def _narrative(winner: dict, attr: dict, field_size: int) -> str:
    horse = winner.get("horse") or winner.get("horse_id", "?")
    sp    = winner.get("sp_dec")
    sp_s  = f"SP {sp:.1f}" if sp else ""

    parts = []
    if attr["or_edge"]:
        or_v = winner.get("official_rating")
        or_r = winner.get("or_rank_in_field")
        parts.append(f"OR underdog (#{or_r}/{field_size} = {or_v})")
    if attr["or_dominant"]:
        or_v = winner.get("official_rating")
        parts.append(f"OR dominant ({or_v})")
    if attr["speed_won"]:
        parts.append(f"RPR best ({winner.get('rpr')})")
    if attr["weight_edge"]:
        parts.append(f"lightest ({winner.get('weight_lbs')}lb)")
    style = attr.get("running_style", "UNKNOWN")
    if style != "UNKNOWN":
        parts.append(style.lower())
    if attr["velo_called_it"]:
        parts.append("VELO ✓")
    elif attr.get("velo_rank"):
        parts.append(f"VELO #{attr['velo_rank']}")
    if attr["market_called_it"]:
        parts.append("fav")

    if not parts:
        parts.append("no dominant signal")

    sp_part = f" ({sp_s})" if sp_s else ""
    return f"{horse}{sp_part} — " + ", ".join(parts)


def attribute_race(race_id: str, course: str, off_time: str,
                   runners: list[dict], scorecards: list[dict],
                   race_signals: dict | None = None) -> dict:
    rs = race_signals or {}
    if not runners:
        return {}

    winner = next((r for r in runners if str(r.get("position", "")).strip() == "1"), None)
    if not winner:
        return {
            "race_id": race_id, "course": course, "off_time": off_time,
            "settled": False, "field_size": len(runners),
            "handicap_class":       rs.get("handicap_class"),
            "pace_scenario_flag":   rs.get("pace_scenario_flag"),
            "handicap_intent_score": rs.get("handicap_intent_score"),
        }

    wid = str(winner["horse_id"])
    n   = len(runners)

    or_rank     = _rank_asc([(str(r["horse_id"]), r.get("official_rating")) for r in runners])
    rpr_rank    = _rank_desc([(str(r["horse_id"]), r.get("rpr")) for r in runners])
    weight_rank = _rank_asc([(str(r["horse_id"]), r.get("weight_lbs")) for r in runners])
    sp_rank     = _rank_asc([(str(r["horse_id"]), r.get("sp_dec")) for r in runners])

    winner["or_rank_in_field"]     = or_rank.get(wid)
    winner["rpr_rank_in_field"]    = rpr_rank.get(wid)
    winner["weight_rank_in_field"] = weight_rank.get(wid)
    winner["sp_rank_in_field"]     = sp_rank.get(wid)

    # running style
    style = _parse_style(winner.get("in_running_comment"))
    winner["running_style"] = style

    # VELO rank — use the first scorecard model's rank for the winner
    velo_sc    = next((s for s in scorecards if str(s.get("horse_id", "")) == wid), None)
    velo_rank  = velo_sc["rank"] if velo_sc else None
    velo_model = velo_sc["model_name"] if velo_sc else None

    # Attribution flags
    # or_edge:     winner carried the lightest OR mark (handicapper underrated it)
    # or_dominant: winner was highest OR (quality horse won)
    or_r = or_rank.get(wid)
    attr = {
        "speed_won":        (None if rpr_rank.get(wid) is None else rpr_rank.get(wid) == 1),
        "or_edge":          or_r is not None and or_r == 1,
        "or_dominant":      or_rank.get(wid) is not None and or_rank.get(wid) == n,
        "weight_edge":      weight_rank.get(wid) == 1,
        "running_style":    style,
        "market_called_it": sp_rank.get(wid) == 1,
        "velo_called_it":   velo_rank == 1,
        "velo_rank":        velo_rank,
        "velo_model":       velo_model,
    }

    all_or  = [r.get("official_rating") for r in runners]
    all_rpr = [r.get("rpr") for r in runners]
    all_tsr = [r.get("tsr") for r in runners]

    return {
        "race_id":    race_id,
        "course":     course,
        "off_time":   off_time,
        "settled":    True,
        "field_size": n,
        "winner": {
            "horse_id":           wid,
            "horse":              winner.get("horse"),
            "sp_dec":             winner.get("sp_dec"),
            "official_rating":    winner.get("official_rating"),
            "rpr":                winner.get("rpr"),
            "tsr":                winner.get("tsr"),
            "weight_lbs":         winner.get("weight_lbs"),
            "btn":                winner.get("btn"),
            "in_running_comment": winner.get("in_running_comment"),
            "running_style":      style,
            "or_rank_in_field":   winner["or_rank_in_field"],
            "rpr_rank_in_field":  winner["rpr_rank_in_field"],
            "weight_rank_in_field": winner["weight_rank_in_field"],
            "sp_rank_in_field":   winner["sp_rank_in_field"],
        },
        "field_context": {
            "avg_or":   _avg(all_or),
            "avg_rpr":  _avg(all_rpr),
            "avg_tsr":  _avg(all_tsr),
            "or_range": f"{min(v for v in all_or if v is not None)}-{max(v for v in all_or if v is not None)}" if any(v for v in all_or if v) else None,
            "rpr_range": f"{min(v for v in all_rpr if v is not None)}-{max(v for v in all_rpr if v is not None)}" if any(v for v in all_rpr if v) else None,
        },
        "attribution": attr,
        "narrative":   _narrative(winner, attr, n),
        "handicap_class":        rs.get("handicap_class"),
        "pace_scenario_flag":    rs.get("pace_scenario_flag"),
        "handicap_intent_score": rs.get("handicap_intent_score"),
    }


# ── Database ─────────────────────────────────────────────────────────────────

def _connect():
    db_url = (
        os.getenv("DATABASE_URL")
        or os.getenv("SUPABASE_DB_URL")
        or os.getenv("DIRECT_URL", "")
    )
    if db_url:
        try:
            import psycopg2
            from psycopg2.extras import RealDictCursor
            conn = psycopg2.connect(db_url, connect_timeout=10)
            return conn, "postgres"
        except Exception as e:
            print(f"  psycopg2 failed: {e} — trying Supabase client")

    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_SERVICE_KEY")
        or os.getenv("SUPABASE_KEY", "")
    )
    if url and key:
        from supabase import create_client
        return create_client(url, key), "supabase"

    return None, None


def _query_pg(conn, sql: str) -> list[dict]:
    from psycopg2.extras import RealDictCursor
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql)
        return [dict(r) for r in cur.fetchall()]


def _query_sb(client, table: str, filters: dict, select: str = "*") -> list[dict]:
    q = client.table(table).select(select)
    for col, val in filters.items():
        if isinstance(val, list):
            q = q.in_(col, val)
        else:
            q = q.eq(col, val)
    return q.execute().data or []


def fetch_data(date_str: str, model_name: str | None) -> tuple[list[dict], list[dict]]:
    conn, mode = _connect()
    if conn is None:
        raise RuntimeError("No database connection — set DATABASE_URL or SUPABASE_URL+KEY")

    if mode == "postgres":
        model_filter = f"AND model_name = '{model_name}'" if model_name else ""
        scorecards = _query_pg(conn, f"""
            SELECT race_id, course, off_time, model_name, rank,
                   horse_id, horse, score, sp_dec, result_position, win
            FROM   canonical_model_scorecards
            WHERE  run_date = '{date_str}'
              AND  win IS NOT NULL
              {model_filter}
            ORDER  BY race_id, rank
        """)
        if not scorecards:
            conn.close()
            return [], []
        race_ids = list({r["race_id"] for r in scorecards})
        ids_sql  = "'" + "','".join(race_ids) + "'"
        runners  = _query_pg(conn, f"""
            SELECT horse_id, race_id, horse,
                   position, btn, sp_dec,
                   official_rating, rpr, tsr,
                   weight_lbs, in_running_comment
            FROM   racing_horse_runs
            WHERE  race_id IN ({ids_sql})
            ORDER  BY race_id, position_int NULLS LAST
        """)
        # keep conn open — ledger enrich below needs it; closed after enrichment block

    else:  # supabase client
        model_filter_q = conn.table("canonical_model_scorecards").select(
            "race_id,course,off_time,model_name,rank,horse_id,horse,score,sp_dec,result_position,win"
        ).eq("run_date", date_str).not_.is_("win", "null")
        if model_name:
            model_filter_q = model_filter_q.eq("model_name", model_name)
        scorecards = model_filter_q.order("race_id").order("rank").execute().data or []
        if not scorecards:
            return [], []
        race_ids = list({r["race_id"] for r in scorecards})
        runners  = _query_sb(
            conn, "racing_horse_runs",
            {"race_id": race_ids},
            "horse_id,race_id,horse,position,btn,sp_dec,official_rating,rpr,tsr,weight_lbs,in_running_comment"
        )

    # ── Enrich runners from official_handicap_ledger (OR + weight pre-race) ──
    # racing_horse_runs only gets OR/weight after full results scrape (EOD).
    # official_handicap_ledger has them from the morning racecard build.
    ledger_rows: list[dict] = []
    try:
        if mode == "postgres":
            ids_sql2 = "'" + "','".join(race_ids) + "'"
            ledger_rows = _query_pg(conn, f"""
                SELECT horse_id, race_id,
                       official_rating, carried_weight_lbs, pounds_from_top,
                       rating_band_lower, rating_band_upper, out_of_handicap
                FROM   official_handicap_ledger
                WHERE  race_date = '{date_str}'
                  AND  race_id IN ({ids_sql2})
            """)
            conn.close()
        else:
            ledger_rows = _query_sb(
                conn, "official_handicap_ledger",
                {"race_date": date_str, "race_id": race_ids},
                "horse_id,race_id,official_rating,carried_weight_lbs,pounds_from_top,rating_band_lower,rating_band_upper,out_of_handicap"
            )
    except Exception as e:
        print(f"  [warn] official_handicap_ledger enrich failed: {e}")

    if ledger_rows:
        ledger_idx = {(str(r["race_id"]), str(r["horse_id"])): r for r in ledger_rows}
        for runner in runners:
            key = (str(runner.get("race_id", "")), str(runner.get("horse_id", "")))
            lrow = ledger_idx.get(key)
            if lrow:
                if runner.get("official_rating") is None:
                    runner["official_rating"] = lrow.get("official_rating")
                if runner.get("weight_lbs") is None:
                    runner["weight_lbs"] = lrow.get("carried_weight_lbs")
                # always carry ledger-only fields
                runner["pounds_from_top"]   = lrow.get("pounds_from_top")
                runner["rating_band_lower"] = lrow.get("rating_band_lower")
                runner["rating_band_upper"] = lrow.get("rating_band_upper")
                runner["out_of_handicap"]   = lrow.get("out_of_handicap")
        print(f"  Ledger enriched {len(ledger_rows)} runner rows with OR/weight")

    return scorecards, runners


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Build race attribution report")
    parser.add_argument("--date",  default=date.today().isoformat(), help="YYYY-MM-DD")
    parser.add_argument("--model", default=None, help="Filter to one model (default: all, picks first rank per race)")
    args = parser.parse_args()

    date_str = args.date
    print(f"\n📊 Race Attribution — {date_str}")
    print("=" * 60)

    print("  Fetching scorecards and runner data…")
    scorecards, runners = fetch_data(date_str, args.model)
    verdicts_signals = _load_verdicts_race_signals(date_str)
    if verdicts_signals:
        print(f"  Loaded verdicts signals for {len(verdicts_signals)} races")

    if not scorecards:
        print(f"  No settled scorecards found for {date_str} — run EOD first.")
        sys.exit(0)

    # Group
    runners_by_race: dict[str, list] = {}
    for r in runners:
        runners_by_race.setdefault(r["race_id"], []).append(r)

    # For scorecards — keep one model per race (first model alphabetically, or filtered)
    sc_by_race: dict[str, list] = {}
    seen_race_model: set = set()
    for sc in scorecards:
        key = (sc["race_id"], sc.get("model_name"))
        if key not in seen_race_model:
            seen_race_model.add(key)
        sc_by_race.setdefault(sc["race_id"], []).append(sc)

    # Pick one model per race (first by model_name alphabetically for consistency)
    sc_winner_by_race: dict[str, list] = {}
    for race_id, scs in sc_by_race.items():
        models = sorted({s["model_name"] for s in scs})
        chosen = models[0] if args.model is None else (args.model if args.model in models else models[0])
        sc_winner_by_race[race_id] = [s for s in scs if s["model_name"] == chosen]

    # Build metadata for race (course, off_time)
    meta_by_race: dict[str, dict] = {}
    for sc in scorecards:
        if sc["race_id"] not in meta_by_race:
            meta_by_race[sc["race_id"]] = {"course": sc.get("course"), "off_time": sc.get("off_time")}

    # Attribution per race
    results = []
    settled  = 0
    no_result = 0
    velo_wins = 0
    speed_wins = 0
    or_edge_wins = 0

    for race_id in sorted(sc_by_race.keys()):
        meta     = meta_by_race.get(race_id, {})
        runnrs   = runners_by_race.get(race_id, [])
        scs      = sc_winner_by_race.get(race_id, [])
        attr     = attribute_race(race_id, meta.get("course", ""), meta.get("off_time", ""), runnrs, scs,
                                   race_signals=verdicts_signals.get(race_id))
        results.append(attr)

        if not attr.get("settled"):
            no_result += 1
            continue
        settled += 1
        a = attr.get("attribution", {})
        if a.get("velo_called_it"):    velo_wins  += 1
        if a.get("speed_won"):         speed_wins  += 1
        if a.get("or_edge"):           or_edge_wins += 1

        # Print one line per race
        print(f"  {meta.get('course','?'):20s} {meta.get('off_time',''):6s}  {attr.get('narrative','')}")

    # Summary
    print()
    print(f"  Settled: {settled}  |  No result: {no_result}")
    if settled:
        print(f"  VELO top pick won:  {velo_wins}/{settled} ({100*velo_wins//settled}%)")
        print(f"  Speed (RPR) won:    {speed_wins}/{settled} ({100*speed_wins//settled}%)")
        print(f"  OR underdog won:    {or_edge_wins}/{settled} ({100*or_edge_wins//settled}%)")

    # Write output
    out = {
        "date":        date_str,
        "settled":     settled,
        "no_result":   no_result,
        "velo_win_pct": round(100 * velo_wins / settled, 1) if settled else None,
        "speed_win_pct": round(100 * speed_wins / settled, 1) if settled else None,
        "or_edge_win_pct": round(100 * or_edge_wins / settled, 1) if settled else None,
        "races": results,
    }
    out_path = OUT_DIR / f"{date_str}_attribution.json"
    out_path.write_text(json.dumps(out, indent=2, default=str))
    print(f"\n  Written → {out_path}")


if __name__ == "__main__":
    main()
