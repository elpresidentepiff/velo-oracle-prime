"""Refusal handling in the Racing Post horse form capture. No network: Playwright is faked."""

from __future__ import annotations

import pytest

from scripts.ops import capture_rp_horse_form_api as mod


class _Response:
    headers = {"server": "test", "content-type": "text/html", "set-cookie": "secret=1"}

    def __init__(self, status: int) -> None:
        self.status = status

    def text(self) -> str:
        return "Access denied"

    def json(self) -> dict:
        return {"form": {"1": {}}}


class _Fake:
    """Stands in for playwright, firefox, context, page and request."""

    def __init__(self, statuses: list[int]) -> None:
        self.statuses, self.form_calls = statuses, 0
        self.firefox = self.request = self

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def launch_persistent_context(self, *a, **k):
        return self

    def new_page(self):
        return self

    def goto(self, *a, **k):
        return None

    def close(self):
        return None

    def get(self, url):
        if "/form?" not in url:
            return _Response(200)
        self.form_calls += 1
        return _Response(self.statuses[self.form_calls - 1])


def _run(monkeypatch, tmp_path, statuses):
    fake = _Fake(statuses)
    monkeypatch.setattr(mod, "_import_playwright", lambda: fake)
    urls = tmp_path / "urls.txt"
    urls.write_text("\n".join(
        f"https://www.racingpost.com/profile/horse/{i + 1}/h{i}/form" for i in range(len(statuses))))
    return fake, mod.capture(urls, "t", tmp_path, tmp_path, 0, None, True)


@pytest.mark.parametrize("status", [401, 403, 429])
def test_stops_after_consecutive_refusals(monkeypatch, tmp_path, status):
    fake, out = _run(monkeypatch, tmp_path, [status] * 400)
    assert fake.form_calls == mod.MAX_CONSECUTIVE_REFUSALS
    assert out["status"] == "FAIL_SOURCE_REFUSED"
    assert out["horses_not_attempted"] == 390
    assert out["refusal_evidence"]["body_head"] == "Access denied"
    assert "secret" not in str(out)


def test_isolated_refusals_do_not_stop_the_run(monkeypatch, tmp_path):
    fake, out = _run(monkeypatch, tmp_path, ([403] * 9 + [200] * 11) * 2)
    assert fake.form_calls == 40
    assert out["status"] == "PASS"


def test_406_keeps_the_existing_rate_floor(monkeypatch, tmp_path):
    fake, out = _run(monkeypatch, tmp_path, [406] * 30)
    assert fake.form_calls == 30
    assert out["status"] == "FAIL_CAPTURE_RATE_COLLAPSED"
