"""Backfill pick prices from FormFav snapshots (read-only; writes a CSV, never the database).

For every latest velo_verdicts pick: FormFav best_win at T-30 minutes and the last quote before
the off, each with its own capture time. These are RECONSTRUCTED prices, not what was seen at
pick time, so they do not belong in captured_odds_dec.

Usage: python backfill_pick_prices.py --env /path/.env --out prices.csv [--since 2026-11-01]
"""

import argparse
import csv
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
FIELDS = [
    "race_id", "race_date", "off_utc", "horse_id", "horse", "verdict_at", "verdict_before_off",
    "price_source", "t30_price", "t30_at", "close_price", "close_at", "sp_dec", "is_win", "status",
]


def load_env(path):
    env = {}
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.strip().split("=", 1)
                env[key.removeprefix("export ").strip()] = value.strip().strip("\"'")
    return env


class Reader:
    def __init__(self, url, key):
        self.base = url.rstrip("/") + "/rest/v1/"
        self.headers = {"apikey": key, "Authorization": "Bearer " + key}

    def get(self, table, params):
        request = urllib.request.Request(
            self.base + table + "?" + urllib.parse.urlencode(params), headers=self.headers
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)

    def pages(self, table, params, size=1000):
        offset = 0
        while True:
            rows = self.get(table, params + [("limit", size), ("offset", offset)])
            yield from rows
            if len(rows) < size:
                return
            offset += size


def base_name(name):
    return re.sub(r"\([^)]*\)", "", name or "").strip()


def norm(name):
    return re.sub(r"[^a-z0-9]", "", base_name(name).lower())


def quote(db, horse, off, until):
    """Latest quote for this horse at or before `until`, from a race on the off date."""
    rows = db.get("formfav_market_snapshots", [
        ("select", "horse_name,best_win,captured_at,provider_race_key"),
        ("horse_name", "in.(" + ",".join('"%s"' % n.replace('"', "") for n in sorted({horse, base_name(horse)})) + ")"),
        ("captured_at", "gte." + (off - timedelta(hours=12)).isoformat()),
        ("captured_at", "lte." + until.isoformat()),
        ("best_win", "gt.1"),
        ("order", "captured_at.desc"),
        ("limit", 20),
    ])
    day = off.date().isoformat()
    for row in rows:
        if norm(row["horse_name"]) == norm(horse) and day in row["provider_race_key"]:
            return row["best_win"], row["captured_at"]
    return None, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--since", default="2026-11-01")
    args = parser.parse_args()
    env = load_env(args.env)
    db = Reader(env["SUPABASE_URL"], env.get("SUPABASE_SERVICE_KEY") or env["SUPABASE_SERVICE_ROLE_KEY"])

    latest = {}
    for row in db.pages("velo_verdicts", [
        ("select", "race_id,top_rank_horse_id,generated_at"),
        ("generated_at", "gte." + args.since),
        ("order", "generated_at.asc,id.asc"),
    ]):
        latest[row["race_id"]] = row

    ids = sorted(latest)
    races, runs = {}, {}
    for start in range(0, len(ids), 100):
        chunk = "in.(" + ",".join('"%s"' % i for i in ids[start:start + 100]) + ")"
        for row in db.pages("races", [("select", "race_id,date,time"), ("race_id", chunk), ("order", "race_id")]):
            races[row["race_id"]] = row
        for row in db.pages("racing_horse_runs", [
            ("select", "race_id,horse_id,horse,sp_dec,is_win"), ("race_id", chunk), ("order", "id"),
        ]):
            runs[(row["race_id"], row["horse_id"])] = row

    counts = {}
    with open(args.out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, FIELDS)
        writer.writeheader()
        for race_id in ids:
            verdict, race = latest[race_id], races.get(race_id)
            run = runs.get((race_id, verdict["top_rank_horse_id"]))
            out = {"race_id": race_id, "horse_id": verdict["top_rank_horse_id"],
                   "verdict_at": verdict["generated_at"], "price_source": "FORMFAV_BEST_WIN_BACKFILL"}
            if not race or not race.get("time") or not run:
                out["status"] = "NO_RACE_OR_RESULT"
            else:
                off = datetime.fromisoformat(f"{race['date']}T{race['time']}").replace(tzinfo=LONDON)
                off = off.astimezone(ZoneInfo("UTC"))
                made = datetime.fromisoformat(verdict["generated_at"].replace("Z", "+00:00"))
                t30, t30_at = quote(db, run["horse"], off, off - timedelta(minutes=30))
                close, close_at = quote(db, run["horse"], off, off - timedelta(seconds=1))
                out.update(race_date=race["date"], off_utc=off.isoformat(), horse=run["horse"],
                           verdict_before_off=made < off, t30_price=t30, t30_at=t30_at,
                           close_price=close, close_at=close_at, sp_dec=run["sp_dec"], is_win=run["is_win"],
                           status="OK" if t30 and close else "NO_QUOTE")
            counts[out["status"]] = counts.get(out["status"], 0) + 1
            writer.writerow(out)
    print(len(ids), "picks", counts)


if __name__ == "__main__":
    main()
