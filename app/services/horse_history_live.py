"""Live history fetch for the horse-history shadow. Reads Supabase over REST with the
service key. Read-only. Never raises into scoring: callers get (frame, status)."""

from __future__ import annotations

import os
import time
import urllib.parse
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from app.services.horse_history_features import normalise_name

# 2026-12-09: Supabase returns HTTP 500 for raceform OR-queries with ~7+ ilike
# branches (statement timeout ~8.3s; ~1.4s per branch, measured). Batch of 4 leaves
# ~2s headroom. Larger batches were silently failing every morning run.
_BATCH = 4
_RACEFORM_COLS = "horse,date,course,dist,going,class_raw,type,pos,or_rating,ran,draw,age,wgt,sp,jockey,trainer"
_RHR_COLS = "horse,run_date,course,distance_f,going,race_class,position,sp,race_type,jockey,trainer"


def _clean(name: str) -> str:
    return str(name or "").replace('"', "").replace(",", " ").replace("(", " ").replace(")", " ").strip()


def _get(table: str, params: dict) -> list[dict]:
    import requests

    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY")
    if not base or not key:
        raise RuntimeError("SUPABASE_URL / service key not set")
    url = f"{base}/rest/v1/{table}?" + urllib.parse.urlencode(params, safe='(),.*"')
    r = requests.get(url, headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=60)
    r.raise_for_status()
    return r.json()


def _batches(names: list[str]) -> Iterable[list[str]]:
    for i in range(0, len(names), _BATCH):
        yield names[i : i + _BATCH]


def fetch_history(names: list[str], since: str = "2017-01-01") -> tuple[pd.DataFrame, dict[str, set[str]]]:
    """History rows for these horses, from raceform (2017-2025) and racing_horse_runs (2026+).

    Returns columns: horse, date, course, dist, going, class_raw, type, pos, or_rating,
    ran, draw, age, wgt, sp, source. Also returns failed sources by normalised
    name. A failed fetch is not the same as zero career starts."""
    wanted = {normalise_name(n) for n in names if n}

    def _fetch_batch(batch: list[str]) -> tuple[list[dict], dict[str, set[str]]]:
        failed: dict[str, set[str]] = {}

        def rf_params(b: list[str]) -> dict:
            # raceform horse names carry a country suffix, so match on prefix then filter.
            orf = ",".join(f"horse.ilike.{n}*" for n in b)
            return {"select": _RACEFORM_COLS, "or": f"({orf})", "date": f"gte.{since}", "limit": 100000}

        def rhr_params(b: list[str]) -> dict:
            inlist = ",".join(f'"{n}"' for n in b)
            return {"select": _RHR_COLS, "horse": f"in.({inlist})", "run_date": f"gte.{since}", "limit": 100000}

        def fetch(table: str, make_params, b: list[str], depth: int = 0) -> list[dict]:
            """One batch of names, adaptive to intermittent server-side 500s.

            Supabase statement timeout on raceform queries varies with load
            (measured 2026-12-09: 6 names OK at 12:00, 4 names 500 at 12:08,
            even 1 name 500 at 12:16 during a load spike, OK again at 12:20).
            Strategy: on failure, halve the batch and retry recursively; at a
            single name, retry a few times across short pauses; and never burn
            the whole step budget. Exhausted isolated lookups are reported,
            while a global deadline still fails the lane closed.
            """
            if time.time() > deadline:
                raise TimeoutError(f"fetch_history deadline exceeded while processing {b[:3]} (table={table})")
            try:
                return _get(table, make_params(b))
            except Exception:
                if len(b) > 1 and depth < 4:
                    mid = len(b) // 2
                    return fetch(table, make_params, b[:mid], depth + 1) + fetch(table, make_params, b[mid:], depth + 1)
                for _attempt in range(3):
                    time.sleep(5 * (_attempt + 1))  # 5s, 10s, 15s — ease off while the server is struggling
                    if time.time() > deadline:
                        raise TimeoutError(
                            f"fetch_history deadline exceeded while retrying {b[:3]} (table={table})"
                        ) from None
                    try:
                        return _get(table, make_params(b))
                    except Exception:
                        continue
                for name in b:
                    failed.setdefault(normalise_name(name), set()).add(table)
                return []

        batch_rows: list[dict] = []
        for r in fetch("raceform", rf_params, batch):
            if normalise_name(r.get("horse")) in wanted:
                r["source"] = "raceform"
                batch_rows.append(r)
        for r in fetch("racing_horse_runs", rhr_params, batch):
            if normalise_name(r.get("horse")) in wanted:
                batch_rows.append(
                    {
                        "horse": r.get("horse"),
                        "date": r.get("run_date"),
                        "course": r.get("course"),
                        "dist": None,
                        "going": r.get("going"),
                        "class_raw": r.get("race_class"),
                        "type": r.get("race_type"),
                        "pos": r.get("position"),
                        "or_rating": None,
                        "ran": None,
                        "draw": None,
                        "age": None,
                        "wgt": None,
                        "sp": r.get("sp"),
                        "dist_f": r.get("distance_f"),
                        "source": "racing_horse_runs",
                        "jockey": r.get("jockey"),
                        "trainer": r.get("trainer"),
                    }
                )
        return batch_rows, failed

    batches = list(_batches(sorted({_clean(n) for n in names if n})))
    # Stay inside the raceday step timeout (900s default) with margin.
    deadline = time.time() + int(os.environ.get("HH_FETCH_DEADLINE_SECONDS", "720"))
    rows: list[dict] = []
    failed: dict[str, set[str]] = {}
    if batches:
        # Batches are independent read-only queries. Each raceform OR query costs
        # ~6s server-side, so a full card (500+ horses) serialised to ~14 minutes;
        # four in parallel brings it to ~4 without changing what is fetched.
        with ThreadPoolExecutor(max_workers=4) as pool:
            for batch_rows, batch_failures in pool.map(_fetch_batch, batches):
                rows.extend(batch_rows)
                for name, sources in batch_failures.items():
                    failed.setdefault(name, set()).update(sources)
    return pd.DataFrame(rows), failed


MODEL_TAG = "horse_history_candidate_v1"


def _table_has_column(base: str, key: str, table: str, column: str) -> bool:
    """Feature-detect a table column via the PostgREST OpenAPI spec (one cheap GET).

    2026-12-09: the horse_history_shadow table has no detail column yet, and
    PostgREST rejects a POST that names a missing column — so detail is only
    sent once the operator has added it (ALTER TABLE ... ADD COLUMN detail text).
    """
    try:
        import requests

        spec = requests.get(f"{base}/rest/v1/", headers={"apikey": key}, timeout=30).json()
        return column in spec.get("definitions", {}).get(table, {}).get("properties", {})
    except Exception:
        return False


def write_shadow_rows(date: str, status: str, runners: list[dict], detail: str = "") -> str:
    """Upsert shadow rows into horse_history_shadow. Returns 'WRITTEN' or an error note.

    Always writes one status row (horse='__run__') so a missing day is visible.
    The error detail rides on that row when the table has a detail column; it is
    always kept in the local dated artifact either way.
    Never raises: the morning run must not stop for a shadow write.
    """
    from datetime import UTC, datetime

    import requests

    base = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY")
    if not base or not key:
        return "NO_CREDENTIALS"
    include_detail = _table_has_column(base, key, "horse_history_shadow", "detail")
    now = datetime.now(UTC).isoformat()
    rows = [
        {
            "run_date": date,
            "race_id": str(r.get("race_id")),
            "horse": str(r.get("horse")),
            "horse_key": str(r.get("horse")),
            "model": MODEL_TAG,
            "prob": r.get("prob"),
            "rank_in_race": r.get("rank_in_race"),
            "runs_prior": r.get("runs_prior"),
            "history_known": r.get("history_known"),
            "status": status,
            "production_influence": False,
            "generated_at": now,
        }
        for r in runners
    ]
    rows.append(
        {
            "run_date": date,
            "race_id": "__run__",
            "horse": "__run__",
            "horse_key": None,
            "model": MODEL_TAG,
            "prob": None,
            "rank_in_race": None,
            "runs_prior": None,
            "history_known": None,
            "status": status,
            "production_influence": False,
            "generated_at": now,
            "detail": detail[:500],
        }
    )
    seen, unique = set(), []
    for row in rows:
        k = (row["race_id"], row["horse"])
        if k not in seen:
            seen.add(k)
            unique.append(row)
    rows = unique
    if not include_detail:
        # The table has no detail column yet: PostgREST would reject the whole
        # POST. Strip it locally; the dated JSON artifact keeps the full message.
        for row in rows:
            row.pop("detail", None)
    try:
        r = requests.post(
            f"{base}/rest/v1/horse_history_shadow?on_conflict=run_date,race_id,horse",
            json=rows,
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=minimal",
            },
            timeout=60,
        )
        r.raise_for_status()
        return "WRITTEN"
    except Exception as exc:  # shadow never blocks the run
        return f"WRITE_FAILED {type(exc).__name__}"
