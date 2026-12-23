"""Freeze the live pick's price at T-30 and at the close, with source and capture times.

Run every 5 minutes. For each race today with a verdict:
  T30   - 0 < minutes to off <= 32: latest FormFav best_win for the pick and for the favourite.
  CLOSE - after the off: the last quote before the off, for the same verdict pick as the T30 row.
Rows are append-only and unique per (race_id, capture_kind). A missing price is recorded, never
filled. Without --write nothing is written.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.audit.backfill_pick_prices import Reader, base_name, load_env, norm  # noqa: E402

TABLE = "pick_price_captures"
SOURCE = "FORMFAV_BEST_WIN"
LONDON = ZoneInfo("Europe/London")
T30_WINDOW_MIN = 32
LAST_CHANCE_MIN = 27  # below this a missing price is written down as NO_QUOTE
STALE_AFTER_MIN = 15
CLOSE_LOOKBACK = timedelta(hours=6)


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def off_time(race: dict) -> datetime:
    local = datetime.fromisoformat(f"{race['date']}T{race['time']}").replace(tzinfo=LONDON)
    return local.astimezone(timezone.utc)


def race_quotes(db, horse: str, off: datetime, until: datetime) -> tuple[str | None, dict]:
    """Find the FormFav race through the pick's name, then the latest quote per runner."""
    names = ",".join('"%s"' % n.replace('"', "") for n in sorted({horse, base_name(horse)}))
    hits = db.get("formfav_market_snapshots", [
        ("select", "horse_name,provider_race_key"),
        ("horse_name", f"in.({names})"),
        ("captured_at", "gte." + (off - CLOSE_LOOKBACK).isoformat()),
        ("captured_at", "lte." + until.isoformat()),
        ("order", "captured_at.desc"),
        ("limit", 20),
    ])
    day = off.date().isoformat()
    key = next((h["provider_race_key"] for h in hits if day in h["provider_race_key"]), None)
    if not key:
        return None, {}
    rows = db.get("formfav_market_snapshots", [
        ("select", "horse_name,best_win,quote_count,captured_at"),
        ("provider_race_key", "eq." + key),
        ("captured_at", "lte." + until.isoformat()),
        ("best_win", "gt.1"),
        ("order", "captured_at.desc"),
        ("limit", 200),
    ])
    latest: dict[str, dict] = {}
    for row in rows:
        latest.setdefault(norm(row["horse_name"]), row)
    return key, latest


def build_row(kind: str, verdict: dict, horse: str, off: datetime, now: datetime,
              key: str | None, quotes: dict) -> dict:
    pick = quotes.get(norm(horse))
    # A withdrawn horse stops being quoted: only runners in the newest sweep can be favourite.
    newest = max((parse_time(q["captured_at"]) for q in quotes.values()), default=None)
    live = [q for q in quotes.values() if newest - parse_time(q["captured_at"]) <= timedelta(minutes=2)]
    favourite = min(live, key=lambda q: float(q["best_win"]), default=None)
    reference = min(now, off)
    status = "NO_QUOTE"
    if pick:
        age = (reference - parse_time(pick["captured_at"])).total_seconds() / 60
        status = "STALE" if age > STALE_AFTER_MIN else "OK"
    return {
        "race_id": verdict["race_id"],
        "capture_kind": kind,
        "horse_id": verdict["top_rank_horse_id"],
        "horse": horse,
        "verdict_id": verdict["id"],
        "verdict_generated_at": verdict["generated_at"],
        "off_at": off.isoformat(),
        "captured_at": now.isoformat(),
        "price_source": SOURCE,
        "provider_race_key": key,
        "price_dec": pick["best_win"] if pick else None,
        "quote_at": pick["captured_at"] if pick else None,
        "quote_count": pick["quote_count"] if pick else None,
        "favourite_horse": favourite["horse_name"] if favourite else None,
        "favourite_price_dec": favourite["best_win"] if favourite else None,
        "status": status,
    }


def plan(db, now: datetime) -> list[dict]:
    today = now.astimezone(LONDON).date().isoformat()
    races = {r["race_id"]: r for r in db.pages("races", [
        ("select", "race_id,date,time"), ("date", "eq." + today), ("order", "race_id")])}
    due = {rid: off_time(r) for rid, r in races.items() if r.get("time")}
    due = {rid: off for rid, off in due.items() if off - now <= timedelta(minutes=T30_WINDOW_MIN)}
    if not due:
        return []
    ids = "in.(" + ",".join('"%s"' % i for i in sorted(due)) + ")"
    done = {(r["race_id"], r["capture_kind"]): r for r in db.pages(TABLE, [
        ("select", "race_id,capture_kind,verdict_id,horse_id,horse,verdict_generated_at"),
        ("race_id", ids), ("order", "race_id,capture_kind")])} if db.has_table else {}
    verdicts: dict[str, dict] = {}
    for row in db.pages("velo_verdicts", [
        ("select", "id,race_id,top_rank_horse_id,generated_at"), ("race_id", ids),
        ("generated_at", "lte." + now.isoformat()), ("order", "generated_at.asc,id.asc")]):
        verdicts[row["race_id"]] = row

    rows = []
    for race_id, off in sorted(due.items()):
        first = done.get((race_id, "T30"))
        if now < off:
            kind, verdict = "T30", verdicts.get(race_id)
            if first or not verdict:
                continue
        else:
            kind = "CLOSE"
            if not first or (race_id, "CLOSE") in done:
                continue
            verdict = {"race_id": race_id, "id": first["verdict_id"],
                       "top_rank_horse_id": first["horse_id"],
                       "generated_at": first["verdict_generated_at"]}
        horse = first["horse"] if first else None
        if not horse:
            found = db.get("racing_horse_runs", [
                ("select", "horse"), ("horse_id", "eq." + str(verdict["top_rank_horse_id"])),
                ("order", "run_date.desc"), ("limit", 1)])
            horse = found[0]["horse"] if found else None
        if not horse:
            print(f"SKIP {race_id}: no name for horse {verdict['top_rank_horse_id']}")
            continue
        key, quotes = race_quotes(db, horse, off, min(now, off - timedelta(seconds=1)))
        row = build_row(kind, verdict, horse, off, now, key, quotes)
        if kind == "T30" and row["status"] != "OK" and off - now > timedelta(minutes=LAST_CHANCE_MIN):
            continue  # try again on the next run
        rows.append(row)
    return rows


class Database(Reader):
    has_table = True

    def insert(self, rows: list[dict]) -> None:
        request = urllib.request.Request(
            f"{self.base}{TABLE}?on_conflict=race_id,capture_kind",
            data=json.dumps(rows).encode(),
            headers={**self.headers, "Content-Type": "application/json",
                     "Prefer": "resolution=ignore-duplicates,return=minimal"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=60):
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="insert rows (default: report only)")
    parser.add_argument("--env", help="optional .env file; otherwise the process environment")
    parser.add_argument("--now", help="ISO time to replay, report only")
    args = parser.parse_args()
    if args.now and args.write:
        parser.error("--now is a replay and cannot be combined with --write")
    env = load_env(args.env) if args.env else os.environ
    db = Database(env["SUPABASE_URL"], env.get("SUPABASE_SERVICE_KEY") or env["SUPABASE_SERVICE_ROLE_KEY"])
    db.has_table = not args.now  # a replay ignores earlier captures
    now = parse_time(args.now) if args.now else datetime.now(timezone.utc)
    rows = plan(db, now)
    for row in rows:
        print(row["capture_kind"], row["race_id"], row["horse"], row["price_dec"],
              row["favourite_price_dec"], row["status"])
    if args.write and rows:
        db.insert(rows)
    print(f"{len(rows)} rows {'written' if args.write else 'planned'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
