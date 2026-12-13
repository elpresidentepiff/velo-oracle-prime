#!/usr/bin/env python3
"""
ingest_attribution_to_supabase.py — Push local attribution JSON files to Supabase.

Usage:
    PYTHONPATH=. venv/bin/python scripts/ops/ingest_attribution_to_supabase.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent.parent / ".env")
except ImportError:
    pass

ROOT = Path(__file__).parent.parent.parent
ATTR_DIR = ROOT / "data" / "attribution"


def _get_client():
    url = os.environ.get("SUPABASE_URL") or os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY") or os.environ.get("SUPABASE_ANON_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set")
    from supabase import create_client
    return create_client(url, key)


def parse_file(path: Path) -> list[dict]:
    with open(path) as f:
        d = json.load(f)
    race_date = d.get("date") or path.stem.split("_")[0]
    rows = []
    for race in d.get("races", []):
        if not race.get("settled"):
            continue
        w = race.get("winner") or {}
        a = race.get("attribution") or {}
        fc = race.get("field_context") or {}
        rows.append({
            "race_date":               race_date,
            "race_id":                 str(race.get("race_id", "")),
            "course":                  race.get("course"),
            "off_time":                race.get("off_time"),
            "settled":                 race.get("settled"),
            "field_size":              race.get("field_size"),
            "winner_horse_id":         str(w.get("horse_id", "")) or None,
            "winner_horse":            w.get("horse"),
            "winner_sp_dec":           w.get("sp_dec"),
            "winner_or":               w.get("official_rating"),
            "winner_rpr":              w.get("rpr"),
            "winner_tsr":              w.get("tsr"),
            "winner_weight_lbs":       w.get("weight_lbs"),
            "winner_btn":              w.get("btn"),
            "winner_in_running_comment": w.get("in_running_comment"),
            "winner_running_style":    w.get("running_style"),
            "winner_or_rank":          w.get("or_rank_in_field"),
            "winner_rpr_rank":         w.get("rpr_rank_in_field"),
            "winner_weight_rank":      w.get("weight_rank_in_field"),
            "winner_sp_rank":          w.get("sp_rank_in_field"),
            "speed_won":               a.get("speed_won"),
            "or_edge":                 a.get("or_edge"),
            "or_dominant":             a.get("or_dominant"),
            "weight_edge":             a.get("weight_edge"),
            "market_called_it":        a.get("market_called_it"),
            "velo_called_it":          a.get("velo_called_it"),
            "velo_rank":               a.get("velo_rank"),
            "velo_model":              a.get("velo_model"),
            "avg_or":                  fc.get("avg_or"),
            "avg_rpr":                 fc.get("avg_rpr"),
            "avg_tsr":                 fc.get("avg_tsr"),
            "or_range":                fc.get("or_range"),
            "rpr_range":               fc.get("rpr_range"),
            "narrative":               race.get("narrative"),
            "handicap_class":          race.get("handicap_class"),
            "pace_scenario_flag":      race.get("pace_scenario_flag"),
            "handicap_intent_score":   race.get("handicap_intent_score"),
        })
    return rows


def main():
    client = _get_client()
    files = sorted(ATTR_DIR.glob("*_attribution.json"))
    print(f"Found {len(files)} attribution files\n")

    total_inserted = 0
    total_skipped = 0

    for path in files:
        rows = parse_file(path)
        if not rows:
            print(f"  {path.stem}: 0 settled races — skip")
            continue

        # upsert in batches of 500
        for i in range(0, len(rows), 500):
            batch = rows[i:i+500]
            result = client.table("race_attribution").upsert(
                batch, on_conflict="race_date,race_id"
            ).execute()
            total_inserted += len(batch)

        print(f"  {path.stem}: {len(rows)} rows upserted")

    print(f"\nDone — {total_inserted} rows upserted across {len(files)} files")


if __name__ == "__main__":
    main()
