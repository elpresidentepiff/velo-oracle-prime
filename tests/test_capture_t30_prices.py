from datetime import datetime, timedelta, timezone

from scripts.ops.capture_t30_prices import build_row, off_time, plan

OFF = datetime(2026, 12, 26, 13, 0, tzinfo=timezone.utc)
VERDICT = {"id": "v1", "race_id": "r1", "top_rank_horse_id": "h1", "generated_at": "2026-12-26T07:00:00+00:00"}


def quote(name, price, at):
    return {"horse_name": name, "best_win": price, "quote_count": 3, "captured_at": at.isoformat()}


def test_off_time_reads_uk_summer_time():
    assert off_time({"date": "2026-07-01", "time": "14:00:00"}).hour == 13


def test_withdrawn_horse_cannot_be_favourite_and_old_quote_is_stale():
    now = OFF - timedelta(minutes=30)
    quotes = {"pick": quote("Pick", 5, now), "gone": quote("Gone", 1.5, now - timedelta(minutes=40))}
    row = build_row("T30", VERDICT, "Pick (IRE)", OFF, now, "k", quotes)
    assert (row["status"], row["favourite_horse"]) == ("OK", "Pick")
    quotes["pick"] = quote("Pick", 5, now - timedelta(minutes=20))
    assert build_row("T30", VERDICT, "Pick", OFF, now, "k", quotes)["status"] == "STALE"


class FakeDb:
    has_table = True

    def __init__(self, captured=()):
        self.captured = list(captured)

    def pages(self, table, params):
        return {"races": [{"race_id": "r1", "date": "2026-12-26", "time": "13:00:00"}],
                "pick_price_captures": self.captured, "velo_verdicts": [VERDICT]}[table]

    def get(self, table, params):
        return [{"horse": "Pick"}] if table == "racing_horse_runs" else []


def test_missing_price_waits_then_is_recorded():
    assert plan(FakeDb(), OFF - timedelta(minutes=31)) == []
    [row] = plan(FakeDb(), OFF - timedelta(minutes=26))
    assert (row["status"], row["price_dec"]) == ("NO_QUOTE", None)


def test_close_follows_the_t30_pick_and_is_written_once():
    first = {"race_id": "r1", "capture_kind": "T30", "verdict_id": "v0", "horse_id": "h0",
             "horse": "Earlier Pick", "verdict_generated_at": "2026-12-26T06:00:00+00:00"}
    after = OFF + timedelta(minutes=2)
    [row] = plan(FakeDb([first]), after)
    assert (row["capture_kind"], row["horse"]) == ("CLOSE", "Earlier Pick")
    assert plan(FakeDb([first, {**first, "capture_kind": "CLOSE"}]), after) == []
    assert plan(FakeDb(), after) == []
