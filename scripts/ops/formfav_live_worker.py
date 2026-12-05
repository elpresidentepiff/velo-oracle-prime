#!/usr/bin/env python3
"""24/7 FormFav ingestion worker for VÉLØ.

Purpose:
- continuously discover international race meetings;
- refresh race form / scratchings / conditions;
- poll Premium win+place markets as races approach;
- capture Pro/Premium results after the off;
- persist all provider truth to Supabase without altering canonical VÉLØ
  scoring tables.

The worker is deliberately additive. It never writes velo_verdicts,
pipeline_runs, selections or model weights.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import UTC, datetime, timedelta
from typing import Any

from src.velo.formfav_client import FormFavClient, FormFavError, best_live_prices
from src.velo.formfav_evidence_store import build_capture_rows, persist_capture_rows
from src.velo.race_identity import VERIFIED, canonical_race_key, local_race_date, verify_race_identity

POLL_SECONDS = max(20, int(os.getenv("FORMFAV_WORKER_TICK_SECONDS", "30")))
MEETINGS_REFRESH_SECONDS = max(120, int(os.getenv("FORMFAV_MEETINGS_REFRESH_SECONDS", "600")))
FORM_REFRESH_SECONDS = max(300, int(os.getenv("FORMFAV_FORM_REFRESH_SECONDS", "1800")))
# Close to the off the racecard is re-read more often, whatever FORM_REFRESH_SECONDS is, so
# scratchings are current and the card is never older than race_identity.RACECARD_MAX_AGE (3h)
# when the race is shown, frozen or settled.
PREOFF_FORM_WINDOW_MIN = max(30, int(os.getenv("FORMFAV_PREOFF_FORM_WINDOW_MIN", "150")))
PREOFF_FORM_REFRESH_SECONDS = max(300, int(os.getenv("FORMFAV_PREOFF_FORM_REFRESH_SECONDS", "1800")))
RESULT_REFRESH_SECONDS = max(30, int(os.getenv("FORMFAV_RESULT_REFRESH_SECONDS", "60")))
# Results stuck at "pending"/"interim" used to be re-fetched every 60s for the
# whole lookback window, which was most of the call volume. Poll them slower;
# the daily settle sweep (formfav_global_eod) upgrades stragglers afterwards.
RESULT_PENDING_REFRESH_SECONDS = max(60, int(os.getenv("FORMFAV_RESULT_PENDING_REFRESH_SECONDS", "120")))
RESULT_INTERIM_REFRESH_SECONDS = max(120, int(os.getenv("FORMFAV_RESULT_INTERIM_REFRESH_SECONDS", "600")))
COUNTRIES = {
    c.strip().lower()
    for c in os.getenv("FORMFAV_LIVE_COUNTRIES", "gb,ie,us,ca,fr,au,hk,jp").split(",")
    if c.strip()
}
QUERY_TIMEZONE = os.getenv("FORMFAV_LIVE_QUERY_TIMEZONE", "UTC")
PRICE_LOOKAHEAD_MIN = max(15, int(os.getenv("FORMFAV_PRICE_LOOKAHEAD_MIN", "120")))
RESULT_LOOKBACK_MIN = max(30, int(os.getenv("FORMFAV_RESULT_LOOKBACK_MIN", "180")))
RATE_LIMIT_BACKOFF_SECONDS = max(
    300, int(os.getenv("FORMFAV_RATE_LIMIT_BACKOFF_SECONDS", "1800"))
)

_last_meetings_fetch: float = 0.0
_meeting_cache: dict[str, list[dict[str, Any]]] = {}
_last_form: dict[str, float] = {}
_last_prediction: dict[str, float] = {}
_last_price: dict[str, float] = {}
_last_result: dict[str, float] = {}
_last_result_stage: dict[str, str] = {}
_price_forbidden_until: float = 0.0
GLOBAL_EOD_ENABLED = os.getenv("FORMFAV_GLOBAL_EOD", "1") != "0"
GLOBAL_EOD_START_HOUR_UTC = int(os.getenv("FORMFAV_GLOBAL_EOD_START_HOUR_UTC", "5"))
GLOBAL_EOD_DAYS_BACK = max(1, int(os.getenv("FORMFAV_GLOBAL_EOD_DAYS_BACK", "2")))
GLOBAL_EOD_CHECK_SECONDS = 3600
_last_eod_check: float = 0.0
_eod_settle_attempts: dict[str, int] = {}
_provider_rate_limited_until: float = 0.0


def _activate_provider_backoff(exc: BaseException) -> bool:
    """Open one global cooldown after the provider reports HTTP 429.

    Without this, every remaining race in the current 500+ race scan makes
    another doomed request and extends the outage.  Returning ``True`` lets
    callers distinguish a provider-wide limit from an ordinary per-race
    missing-data response.
    """
    global _provider_rate_limited_until
    if "429" not in str(exc) and "rate limit" not in str(exc).lower():
        return False
    _provider_rate_limited_until = max(
        _provider_rate_limited_until,
        time.time() + RATE_LIMIT_BACKOFF_SECONDS,
    )
    return True


def _provider_backoff_remaining() -> int:
    return max(0, int(_provider_rate_limited_until - time.time()))


def _sb_env() -> tuple[str, str]:
    url = (os.getenv("SUPABASE_URL") or "").rstrip("/")
    key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_SERVICE_KEY")
        or os.getenv("SUPABASE_KEY")
        or ""
    )
    if not url or not key:
        raise RuntimeError("Supabase service credentials are missing")
    return url, key


def _sb_request(method: str, path: str, data: Any = None, prefer: str | None = None) -> bytes:
    url, key = _sb_env()
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    body = json.dumps(data, default=str).encode("utf-8") if data is not None else None
    req = urllib.request.Request(f"{url}/rest/v1/{path}", data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        raise RuntimeError(f"Supabase HTTP {exc.code}: {detail}") from exc


def _upsert(table: str, rows: list[dict[str, Any]], conflict: str) -> None:
    if not rows:
        return
    qs = urllib.parse.urlencode({"on_conflict": conflict})
    _sb_request(
        "POST",
        f"{table}?{qs}",
        rows,
        prefer="resolution=merge-duplicates,return=minimal",
    )


def _insert(table: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    _sb_request("POST", table, rows, prefer="return=minimal")


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/formfav_live_worker.py')
        return None


def _race_key(date_str: str, country: str, slug: str, race_no: int) -> str:
    """``date_str`` must be the LOCAL racing date (see src/velo/race_identity.py), never a UTC date."""
    return canonical_race_key(country, date_str, slug, race_no)


def _meeting_dates(now: datetime) -> list[str]:
    # Query yesterday/today/tomorrow in UTC so evening US and early Asian/AUS
    # cards remain visible across timezone boundaries. Today and tomorrow go
    # first: a provider-wide 429 stops the scan, and it must never starve the
    # live cards by repeatedly failing on yesterday's date.
    return [(now.date() + timedelta(days=d)).isoformat() for d in (0, 1, -1)]


def _refresh_meetings(client: FormFavClient, now: datetime) -> None:
    global _last_meetings_fetch, _meeting_cache
    if time.time() - _last_meetings_fetch < MEETINGS_REFRESH_SECONDS:
        return
    # Start from the last known-good cache so a provider-wide cooldown partway
    # through the three-date refresh cannot erase the unvisited race days.
    fresh: dict[str, list[dict[str, Any]]] = dict(_meeting_cache)
    for date_str in _meeting_dates(now):
        try:
            payload = client.meetings(date_str, timezone=QUERY_TIMEZONE)
            meetings = [
                m for m in (payload.get("meetings") or [])
                if isinstance(m, dict)
                and str(m.get("country") or "").lower() in COUNTRIES
                and not m.get("abandoned")
            ]
            fresh[date_str] = meetings
            print(f"[FORMFAV-LIVE] meetings date={date_str} in_scope={len(meetings)}", flush=True)
        except Exception as exc:
            print(f"[FORMFAV-LIVE] meetings ERROR date={date_str}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            fresh[date_str] = _meeting_cache.get(date_str, [])
            if _activate_provider_backoff(exc):
                break
    _meeting_cache = fresh
    _last_meetings_fetch = time.time()


def _form_refresh_seconds(minutes_to_off: float) -> int:
    if minutes_to_off <= PREOFF_FORM_WINDOW_MIN:
        return min(FORM_REFRESH_SECONDS, PREOFF_FORM_REFRESH_SECONDS)
    return FORM_REFRESH_SECONDS


def _mark_form_fetched(race_key: str) -> None:
    """Record a racecard read. The first read of a race after a (re)start is back-dated by a
    per-race fraction of the refresh interval, so a restart does not leave every card due at the
    same moment and the newest stored card stale for hours (readiness gate, 13 Nov 2026)."""
    now = time.time()
    if race_key in _last_form:
        _last_form[race_key] = now
        return
    spread = (zlib.crc32(race_key.encode()) % 1000) / 1000.0
    _last_form[race_key] = now - spread * FORM_REFRESH_SECONDS / 2


def _price_interval_seconds(minutes_to_off: float) -> int | None:
    if minutes_to_off > PRICE_LOOKAHEAD_MIN or minutes_to_off < -10:
        return None
    if minutes_to_off > 60:
        return 300
    if minutes_to_off > 20:
        return 120
    if minutes_to_off > 5:
        return 60
    return 30


def _looks_final(result: dict[str, Any]) -> bool:
    stage = str(
        result.get("resultStage")
        or result.get("stage")
        or result.get("status")
        or result.get("resultStatus")
        or ""
    ).lower()
    if any(token in stage for token in ("correct weight", "final", "official", "settled")):
        return True
    return bool(result.get("correctWeight") is True or result.get("final") is True)


def _persist_form(race_key: str, race_row: dict[str, Any], form: dict[str, Any]) -> None:
    _upsert("formfav_races", [race_row], "provider_race_key")
    # Providers can occasionally emit duplicate saddlecloth numbers in the
    # same payload (e.g. coupled entries / correction rows). De-duplicate the
    # batch before Postgres ON CONFLICT so one insert command never targets the
    # same primary key twice. Preserve the last provider row as freshest truth.
    runners_by_number: dict[int, dict[str, Any]] = {}
    for rr in form.get("runners") or []:
        if not isinstance(rr, dict):
            continue
        number = rr.get("number")
        name = rr.get("name")
        if number is None or not name:
            continue
        n = int(number)
        runners_by_number[n] = {
            "provider_race_key": race_key,
            "runner_number": n,
            "horse_name": str(name),
            "scratched": bool(rr.get("scratched")),
            "form_payload": rr,
            "updated_at": datetime.now(UTC).isoformat(),
        }
    _upsert("formfav_runner_form", list(runners_by_number.values()), "provider_race_key,runner_number")


def _persist_predictions(race_key: str, payload: dict[str, Any]) -> None:
    model_version = payload.get("modelVersion") or payload.get("model_version")
    confidence = payload.get("confidence") or payload.get("confidenceLevel")
    _upsert(
        "formfav_predictions",
        [{
            "provider_race_key": race_key,
            "model_version": str(model_version) if model_version is not None else None,
            "confidence": str(confidence) if confidence is not None else None,
            "predictions_payload": payload,
            "captured_at": datetime.now(UTC).isoformat(),
            "updated_at": datetime.now(UTC).isoformat(),
        }],
        "provider_race_key",
    )


def _persist_prices(race_key: str, prices: dict[str, Any]) -> int:
    rows_by_number: dict[int, dict[str, Any]] = {}
    captured = datetime.now(UTC).isoformat()
    for rr in prices.get("runners") or []:
        if not isinstance(rr, dict) or rr.get("number") is None or not rr.get("name"):
            continue
        summary = best_live_prices(rr)
        n = int(rr["number"])
        rows_by_number[n] = {
            "provider_race_key": race_key,
            "captured_at": captured,
            "runner_number": n,
            "horse_name": str(rr["name"]),
            "best_win": summary.get("best_win"),
            "best_place": summary.get("best_place"),
            "shortest_win": summary.get("shortest_win"),
            "quote_count": summary.get("fresh_quote_count") or 0,
            "market_payload": rr,
        }
    rows = list(rows_by_number.values())
    _insert("formfav_market_snapshots", rows)
    return len(rows)


def _result_refresh_interval(stage: str | None) -> int:
    """Seconds between result polls, by the provider's last-seen race status."""
    if stage == "interim":
        return RESULT_INTERIM_REFRESH_SECONDS
    if stage == "pending":
        return RESULT_PENDING_REFRESH_SECONDS
    return RESULT_REFRESH_SECONDS


def _persist_result(race_key: str, payload: dict[str, Any]) -> None:
    final = _looks_final(payload)
    stage = (
        payload.get("resultStage")
        or payload.get("stage")
        or payload.get("status")
        or payload.get("resultStatus")
    )
    _upsert(
        "formfav_results",
        [{
            "provider_race_key": race_key,
            "result_stage": str(stage) if stage is not None else None,
            "interim": not final,
            "results_payload": payload,
            "settled_at": datetime.now(UTC).isoformat() if final else None,
            "updated_at": datetime.now(UTC).isoformat(),
        }],
        "provider_race_key",
    )


def _persist_track_bias(
    client: FormFavClient, race_key: str, race_row: dict[str, Any], form: dict[str, Any],
    country: str, now: datetime,
) -> None:
    """Store FormFav's barrier/track bias for this race as an append-only snapshot.

    FORMFAV-INGEST-01: the bias packet was only fetched live during enrichment and never stored.
    Fail-soft: a bias error is logged and never stops the racecard capture.
    """
    try:
        # The FormFav endpoint accepts the meeting *slug*, not a display name.
        # Passing labels such as ``Newcastle AW`` or ``Bangor-on-Dee`` caused
        # every request to be rejected and left the table permanently empty.
        venue = str(
            race_row.get("meeting_slug")
            or race_row.get("slug")
            or race_row.get("track")
            or form.get("track")
            or ""
        ).strip()
        if not venue:
            return
        distance = _track_bias_distance_metres(form.get("distance") or race_row.get("distance"))
        condition = form.get("condition") or race_row.get("condition")
        packet = client.track_bias(
            venue=venue, country=country, distance=distance, window=90, condition=condition,
        )
        if not isinstance(packet, dict):
            return
        _insert("formfav_track_bias", [{
            "provider_race_key": race_key,
            "captured_at": now.isoformat(),
            "venue": venue,
            "country": country,
            "distance": None if distance is None else str(distance),
            "condition": None if condition is None else str(condition),
            "window_days": 90,
            # FormFav returns a categorical strength (none/mild/moderate/strong)
            # while the durable compatibility column is numeric.  Preserve the
            # original categorical value in ``payload`` and store the same
            # documented ordinal used by the factual feature builder here.
            "bias_strength": _track_bias_strength_numeric(packet.get("biasStrength")),
            "barrier_stats": packet.get("barrierStats"),
            "payload": packet,
        }])
    except Exception as exc:  # never stop the racecard capture
        # This evidence is optional, but failure must be diagnosable.  The
        # client never includes a key in its exception text; redact defensively
        # anyway so a provider response cannot leak the runtime credential.
        detail = str(exc)
        api_key = os.getenv("FORMFAV_API_KEY") or ""
        if api_key:
            detail = detail.replace(api_key, "[REDACTED]")
        print(f"[FORMFAV-LIVE] TRACK_BIAS_FAILED {race_key}: {type(exc).__name__}: {detail[:300]}",
              file=sys.stderr, flush=True)


def _track_bias_distance_metres(value: Any) -> int | None:
    """Return a valid FormFav metres value, never a human race-distance label.

    FormFav accepts numeric metres (200–5000).  Cards may instead say
    ``3365m``, ``1m 4f`` or ``1m2f``.  An invalid distance makes the entire
    endpoint request fail with HTTP 422, so omit it when it cannot be parsed
    safely rather than turning a usable whole-track bias into a failed call.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        metres = round(value)
        return metres if 200 <= metres <= 5000 else None
    text = str(value).strip().lower()
    metres_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*m(?:et(?:re|er)s?)?", text)
    if metres_match:
        metres = round(float(metres_match.group(1)))
        if 200 <= metres <= 5000:
            return metres
    miles = re.search(r"(\d+(?:\.\d+)?)\s*(?:mi|miles?|m)(?=\s*(?:\d*\s*f)?\s*$)", text)
    furlongs = re.search(r"(\d+(?:\.\d+)?)\s*f(?:urlongs?)?", text)
    if miles or furlongs:
        metres = round((float(miles.group(1)) if miles else 0.0) * 1609.344 + (float(furlongs.group(1)) if furlongs else 0.0) * 201.168)
        return metres if 200 <= metres <= 5000 else None
    return None


def _track_bias_strength_numeric(value: Any) -> float | None:
    """Adapt FormFav's categorical strength to the legacy numeric column.

    The raw categorical field remains in the append-only ``payload``.  This
    numeric projection is deliberately an evidence encoding, not a model score.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return {
        "none": 0.0,
        "mild": 0.33,
        "moderate": 0.66,
        "strong": 1.0,
    }.get(str(value).strip().lower())


def _process_race(client: FormFavClient, date_str: str, meeting: dict[str, Any], mrace: dict[str, Any], now: datetime) -> None:
    global _price_forbidden_until
    if _provider_backoff_remaining() > 0:
        return
    country = str(meeting.get("country") or "").lower()
    track = str(meeting.get("track") or "")
    slug = str(meeting.get("slug") or track)
    race_no = mrace.get("raceNumber")
    if race_no is None:
        return
    race_no = int(race_no)
    start = _parse_dt(mrace.get("startTime"))
    if start is None:
        return
    mins_to_off = (start - now).total_seconds() / 60.0
    # #189: the meetings list is queried by UTC date, but every per-race call is answered by the
    # race's own local racing date. Key and query by the local date, or an evening US race (off
    # after 00:00 UTC) is stored under one race's clock with the next racing day's field.
    race_tz = mrace.get("timezone") or meeting.get("timezone")
    racing_date = local_race_date(start, race_tz)
    if racing_date is None:
        print(
            f"[FORMFAV-LIVE] RACECARD_MISMATCH {country}:{track} R{race_no}: no usable timezone "
            f"({race_tz!r}); race not identified, nothing stored",
            file=sys.stderr, flush=True,
        )
        return
    race_key = _race_key(racing_date, country, slug, race_no)

    # Ignore races long outside the live window.
    if mins_to_off > 24 * 60 or mins_to_off < -RESULT_LOOKBACK_MIN:
        return

    base_race = {
        "provider_race_key": race_key,
        "race_date": racing_date,
        "country": country,
        "track": track,
        "race_number": race_no,
        "race_code": str(mrace.get("raceCode") or "gallops"),
        "start_time": start.isoformat(),
        "timezone": race_tz,
        "status": "abandoned" if mrace.get("abandoned") else "scheduled",
        "meeting_slug": slug,
        "metadata": mrace,
        "updated_at": now.isoformat(),
    }
    _upsert("formfav_races", [base_race], "provider_race_key")

    # Form is comparatively static; refresh periodically for scratchings,
    # track-condition changes and richer Pro analytics.
    last_form = _last_form.get(race_key, 0.0)
    if time.time() - last_form >= _form_refresh_seconds(mins_to_off) and mins_to_off > -30:
        try:
            form = client.race_form(
                date=racing_date,
                track=slug,
                race=race_no,
                country=country,
                timezone=race_tz,
            )
            race_row = dict(base_race)
            # form_meta has its own column: metadata is rewritten every tick with the
            # bare meeting-race dict and would erase it within a minute.
            race_row["form_meta"] = {k: v for k, v in form.items() if k != "runners"}
            identity = verify_race_identity(race_row, form.get("runners"), now=now, require_fresh_racecard=False)
            if identity["status"] != VERIFIED:
                # Never store a racecard under a key whose clock it contradicts.
                _mark_form_fetched(race_key)
                print(
                    f"[FORMFAV-LIVE] RACECARD_MISMATCH {race_key}: {','.join(identity['reasons'])} "
                    f"meeting_off={start.isoformat()} card_off={form.get('startTime')}; form not stored",
                    file=sys.stderr, flush=True,
                )
                return
            _persist_form(race_key, race_row, form)
            _persist_track_bias(client, race_key, race_row, form, country, now)
            capture_rows = build_capture_rows(
                provider_race_key=race_key,
                form=form,
                captured_at=now,
                off_time_utc=start,
            )
            frozen = persist_capture_rows(capture_rows, request=_sb_request)
            _mark_form_fetched(race_key)
            print(
                f"[FORMFAV-LIVE] form OK {country}:{track} R{race_no} "
                f"immutable_factual={len(frozen)}",
                flush=True,
            )

            # Pro's own probability model is captured as an independent benchmark.
            # It never replaces or directly drives VÉLØ's rankings.
            if time.time() - _last_prediction.get(race_key, 0.0) >= 21600:
                try:
                    pred = client.predictions(
                        date=racing_date,
                        track=slug,
                        race=race_no,
                        country=country,
                        timezone=race_tz,
                    )
                    _persist_predictions(race_key, pred)
                    _last_prediction[race_key] = time.time()
                    print(f"[FORMFAV-LIVE] predictions OK {country}:{track} R{race_no}", flush=True)
                except Exception as pred_exc:
                    _activate_provider_backoff(pred_exc)
                    print(
                        f"[FORMFAV-LIVE] predictions ERROR {country}:{track} R{race_no}: {pred_exc}",
                        file=sys.stderr,
                        flush=True,
                    )
        except Exception as exc:
            _activate_provider_backoff(exc)
            print(f"[FORMFAV-LIVE] form ERROR {country}:{track} R{race_no}: {exc}", file=sys.stderr, flush=True)

    # Premium market polling. A Pro trial legitimately returns 403; back off
    # globally for one hour rather than hammering a tier-gated endpoint.
    interval = _price_interval_seconds(mins_to_off)
    if interval is not None and time.time() >= _price_forbidden_until:
        last = _last_price.get(race_key, 0.0)
        if time.time() - last >= interval:
            try:
                prices = client.prices(
                    date=racing_date,
                    track=slug,
                    race=race_no,
                    country=country,
                    timezone=race_tz,
                )
                n = _persist_prices(race_key, prices)
                _last_price[race_key] = time.time()
                print(f"[FORMFAV-LIVE] prices OK {country}:{track} R{race_no} runners={n} tto={mins_to_off:.1f}m", flush=True)
            except FormFavError as exc:
                if "403" in str(exc):
                    _price_forbidden_until = time.time() + 3600
                    print("[FORMFAV-LIVE] prices tier-gated (403); backing off 60m", flush=True)
                elif _activate_provider_backoff(exc):
                    print(
                        f"[FORMFAV-LIVE] provider rate-limited; backing off {_provider_backoff_remaining()}s",
                        flush=True,
                    )
                else:
                    print(f"[FORMFAV-LIVE] prices ERROR {country}:{track} R{race_no}: {exc}", file=sys.stderr, flush=True)
            except Exception as exc:
                print(f"[FORMFAV-LIVE] prices ERROR {country}:{track} R{race_no}: {exc}", file=sys.stderr, flush=True)

    # Result polling starts just after the scheduled off and continues until
    # final/correct-weight or the live lookback window expires.
    if -RESULT_LOOKBACK_MIN <= mins_to_off <= 0:
        last = _last_result.get(race_key, 0.0)
        if time.time() - last >= _result_refresh_interval(_last_result_stage.get(race_key)):
            try:
                result = client.results(
                    date=racing_date,
                    track=slug,
                    race=race_no,
                    country=country,
                    timezone=race_tz,
                )
                _persist_result(race_key, result)
                _last_result[race_key] = time.time()
                _last_result_stage[race_key] = str(result.get("resultStatus") or "").lower()
                print(
                    f"[FORMFAV-LIVE] result OK {country}:{track} R{race_no} final={_looks_final(result)}",
                    flush=True,
                )
                if _looks_final(result):
                    # Final races no longer need repeated result calls in-memory.
                    _last_result[race_key] = time.time() + 10**9
            except FormFavError as exc:
                # A not-yet-resulted race may legitimately 404/empty.
                if "404" not in str(exc):
                    print(f"[FORMFAV-LIVE] result ERROR {country}:{track} R{race_no}: {exc}", file=sys.stderr, flush=True)
                _activate_provider_backoff(exc)
                _last_result[race_key] = time.time()
            except Exception as exc:
                print(f"[FORMFAV-LIVE] result ERROR {country}:{track} R{race_no}: {exc}", file=sys.stderr, flush=True)
                _last_result[race_key] = time.time()


def _maybe_run_global_eod(client: FormFavClient, now: datetime) -> None:
    """Hourly: settle non-final results and run shadow sigma for past race days.

    Shadow only (``formfav_sigma_audits``). Reconciliation reads the DB and
    always runs; the provider re-fetch is skipped during a rate-limit cooldown.
    """
    global _last_eod_check
    if not GLOBAL_EOD_ENABLED or now.hour < GLOBAL_EOD_START_HOUR_UTC:
        return
    if time.time() - _last_eod_check < GLOBAL_EOD_CHECK_SECONDS:
        return
    _last_eod_check = time.time()
    from scripts.ops import formfav_global_eod as eod

    for offset in range(1, GLOBAL_EOD_DAYS_BACK + 1):
        race_date = (now.date() - timedelta(days=offset)).isoformat()
        settle = None
        if _provider_backoff_remaining() <= 0:
            settle = {
                "fetch_result": lambda r: client.results(
                    date=r["race_date"],
                    track=r.get("meeting_slug") or r["track"],
                    race=int(r["race_number"]),
                    country=r["country"],
                    timezone=r.get("timezone") or QUERY_TIMEZONE,
                ),
                "persist_result": _persist_result,
                "is_final": _looks_final,
                "on_error": _activate_provider_backoff,
                "attempts": _eod_settle_attempts,
            }
        try:
            report = eod.run_day(race_date, sb_request=_sb_request, upsert=_upsert, settle=settle)
            print(eod.format_report(report), flush=True)
        except Exception as exc:
            print(f"[FORMFAV-EOD] ERROR date={race_date}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)


def _run_live_cycle(client: FormFavClient, now: datetime) -> int:
    """Capture live evidence before doing any historical settlement work.

    The global EOD sweep can legitimately take minutes across the world card.
    Running it first on container startup starved today's pre-off evidence and
    made an apparently healthy worker temporally useless.  Current/future
    meetings and immutable factual captures therefore have strict priority.
    """
    remaining = _provider_backoff_remaining()
    if remaining > 0:
        print(
            f"[FORMFAV-LIVE] provider cooldown active remaining={remaining}s",
            flush=True,
        )
        return 0

    _refresh_meetings(client, now)
    processed = 0
    for date_str, meetings in list(_meeting_cache.items()):
        for meeting in meetings:
            for mrace in meeting.get("races") or []:
                if not isinstance(mrace, dict) or mrace.get("abandoned"):
                    continue
                _process_race(client, date_str, meeting, mrace, now)
                processed += 1
    print(f"[FORMFAV-LIVE] heartbeat processed={processed} utc={now.isoformat()}", flush=True)
    return processed


def main() -> int:
    client = FormFavClient()
    _sb_env()  # fail fast on durable-storage misconfiguration
    # Fail fast without a zone database: every race would be unidentifiable (#189).
    if local_race_date("2026-11-13T01:54:00Z", "America/Chicago") != "2026-11-12":
        raise SystemExit("[FORMFAV-LIVE] timezone database unavailable; cannot identify races")
    print(
        "[FORMFAV-LIVE] online "
        f"countries={','.join(sorted(COUNTRIES))} tick={POLL_SECONDS}s "
        f"price_window={PRICE_LOOKAHEAD_MIN}m results_window={RESULT_LOOKBACK_MIN}m",
        flush=True,
    )
    while True:
        now = datetime.now(UTC)
        try:
            _run_live_cycle(client, now)
            # Historical settlement is intentionally lower priority than the
            # time-sensitive live capture above. DB reconciliation still runs
            # when the provider enters cooldown.
            _maybe_run_global_eod(client, now)
        except Exception as exc:
            print(f"[FORMFAV-LIVE] LOOP ERROR {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
