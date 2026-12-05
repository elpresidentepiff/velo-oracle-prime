#!/usr/bin/env python3
"""One-shot cloud probe: can Racing Post be logged into and captured from Railway?

Runs the same three things the laptop does, headless, with RP_EMAIL / RP_PASSWORD
from the environment: auto_login -> session health probe -> racecards index
capture. Prints a JSON verdict (never the password). Exit 0 always so the
verdict is readable in the deploy log; the verdict field says PASS or FAIL.
"""
from __future__ import annotations

import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.ops.racing_post_account_collector import DEFAULT_PROFILE_DIR  # noqa: E402


def login_page_diag() -> dict:
    """What does the sign-in page look like from this network? No credentials used."""
    from playwright.sync_api import sync_playwright

    from scripts.ops.racing_post_account_collector import RP_AUTH_LOGIN_URL

    d: dict = {}
    try:
        with sync_playwright() as p:
            b = p.firefox.launch(headless=True)
            page = b.new_page(viewport={"width": 1400, "height": 1000})
            resp = page.goto(RP_AUTH_LOGIN_URL, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(6000)
            html = page.content()
            d["http_status"] = resp.status if resp else None
            d["final_url"] = page.url
            d["title"] = page.title()
            d["email_field"] = page.locator("#email").count()
            d["password_field"] = page.locator("#password").count()
            d["consent_banner"] = page.locator("#truste-consent-button").count()
            d["iframes"] = [f.url[:90] for f in page.frames][:8]
            low = html.lower()
            d["markers"] = [m for m in ("captcha", "datadome", "cloudflare", "access denied", "blocked", "px-captcha", "challenge") if m in low]
            try:
                d["body_head"] = " ".join(page.inner_text("body")[:400].split())
            except Exception:
                d["body_head"] = ""
            b.close()
    except Exception as exc:  # diagnostic only
        d["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    return d


def cloud_login(b) -> dict:
    """Sign in on a fresh profile: dismiss the consent dialog, then type the credentials.

    A fresh container has no saved consent cookie, so Racing Post shows its cookie
    dialog over the form. Cloud-only; the laptop's auto_login is untouched.
    """
    import os

    from scripts.ops.racing_post_account_collector import RP_AUTH_LOGIN_URL

    email = (os.getenv("RP_EMAIL") or "").strip()
    password = os.getenv("RP_PASSWORD") or ""
    d: dict = {"email_present": bool(email), "password_present": bool(password)}
    if not (email and password):
        d["status"] = "SKIPPED_NO_CREDENTIALS"
        return d
    try:
        if True:
            page = b.new_page()
            page.goto(RP_AUTH_LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(6000)
            # Railway reuses the persistent profile between cron attempts. If
            # the saved RP session is still valid, /auth/login/ redirects to
            # the signed-in home page and the form never mounts. The previous
            # implementation waited on #email until it timed out, turning a
            # healthy session into a false cloud-login failure. Reuse that
            # authenticated session and only drive the form on a fresh one.
            d["final_url_before_login"] = page.url
            d["rp_authenticated_cookie_before_login"] = any(
                c["name"] == "rp_authenticated" for c in b.cookies()
            )
            login_form_count = page.locator("#email").count()
            if (
                d["rp_authenticated_cookie_before_login"]
                and login_form_count == 0
                and "/auth/login" not in page.url
            ):
                d["session_reused"] = True
                d["login_form_still_present"] = False
                try:
                    d["page_text_head"] = " ".join(page.inner_text("body")[:300].split())
                except Exception:
                    import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/rp_cloud_probe.py')
                    pass
                d["rp_authenticated_cookie"] = True
                d["status"] = "PASS"
                page.close()
                return d
            d["buttons_before"] = page.evaluate(
                "[...document.querySelectorAll('button,a[role=button]')].slice(0,14)"
                ".map(e => (e.id || '') + '|' + (e.innerText || '').trim().slice(0, 28))"
            )
            d["covered_by"] = page.evaluate(
                "(() => { const e = document.querySelector('#email'); if (!e) return 'no #email';"
                " const r = e.getBoundingClientRect();"
                " const t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);"
                " return t ? (t.tagName + '#' + (t.id || '') + '.' + String(t.className).slice(0, 40)) : 'none'; })()"
            )
            d["consent_clicked"] = page.evaluate(
                "(() => { for (const s of ['#truste-consent-button', '#truste-consent-required']) {"
                " const e = document.querySelector(s); if (e) { e.click(); return s; } } return null; })()"
            )
            page.wait_for_timeout(3000)
            page.evaluate(
                "document.querySelectorAll('#truste-consent-track, #consent_blackbar, .truste_overlay, "
                ".truste_box_overlay, #truste-consent-content').forEach(e => e.remove())"
            )
            d["covered_by_after"] = page.evaluate(
                "(() => { const e = document.querySelector('#email'); if (!e) return 'no #email';"
                " const r = e.getBoundingClientRect();"
                " const t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);"
                " return t ? (t.tagName + '#' + (t.id || '')) : 'none'; })()"
            )
            page.click("#email", force=True, timeout=20000)
            page.type("#email", email, delay=25)
            page.click("#password", force=True, timeout=20000)
            page.type("#password", password, delay=25)
            page.locator("#password").blur()
            page.wait_for_timeout(500)
            page.locator('button[type="submit"]').first.click(force=True, timeout=20000)
            page.wait_for_timeout(8000)
            try:
                page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/rp_cloud_probe.py')
                pass
            d["final_url"] = page.url
            d["login_form_still_present"] = bool(page.locator("#password").count())
            try:
                d["page_text_head"] = " ".join(page.inner_text("body")[:300].split())
            except Exception:
                import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/rp_cloud_probe.py')
                pass
            d["rp_authenticated_cookie"] = any(c["name"] == "rp_authenticated" for c in b.cookies())
        d["status"] = "PASS" if (d["rp_authenticated_cookie"] and not d["login_form_still_present"]) else "FAIL"
    except Exception as exc:
        d["status"] = "FAIL"
        d["reason"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    return d


def cloud_capture(b, date: str) -> dict:
    tomorrow = (datetime.date.fromisoformat(date) + datetime.timedelta(days=1)).isoformat()
    """Capture the logged-in racecards pages. Cloud-only: a logged-in page never reaches
    'networkidle' (ads and trackers keep polling), so wait for the DOM plus a fixed settle time.
    """
    import re

    out_dir = ROOT / "data" / "racing_post_account_raw" / date
    out_dir.mkdir(parents=True, exist_ok=True)
    pages = [
        ("rp-index", "https://www.racingpost.com/racecards"),
        ("rp-all-races", f"https://www.racingpost.com/racecards/{date}"),
        ("rp-tomorrow", f"https://www.racingpost.com/racecards/{tomorrow}"),
    ]
    res: dict = {}
    if True:
        for label, url in pages:
            info: dict = {}
            try:
                page = b.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(6000)
                try:
                    page.wait_for_load_state("networkidle", timeout=25000)
                except Exception:
                    import logging as _lg; _lg.getLogger(__name__).debug('Swallowed exception in scripts/ops/rp_cloud_probe.py')
                    pass
                # Meetings below the fold load as the page scrolls; walk down and back up.
                for _ in range(12):
                    page.mouse.wheel(0, 1800)
                    page.wait_for_timeout(1200)
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                page.wait_for_timeout(3000)
                info["scroll_height"] = page.evaluate("document.body.scrollHeight")
                html = page.content()
                try:
                    visible = page.inner_text("body")
                except Exception:
                    visible = ""
                page.close()
                (out_dir / f"{label}.html").write_text(html, encoding="utf-8")
                info["kb"] = len(html.encode("utf-8")) // 1024
                for label_date, tag in ((date, "today"), (tomorrow, "tomorrow")):
                    found = set(re.findall(r"/racecards/(\d+)/([^/\"\\\\]+)/" + re.escape(label_date) + r"/(\d+)", html))
                    info[f"race_urls_{tag}"] = len(found)
                    info[f"venues_{tag}"] = sorted({slug for _cid, slug, _rid in found})[:40]
                info["steven_in_page"] = "Steven" in visible
            except Exception as exc:
                info["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
            res[label] = info
    return res


def main() -> int:
    date = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")  # noqa: UP017 - container is py3.10
    out: dict = {"date": date, "steps": {}}

    out["steps"]["login_page"] = login_page_diag()
    print("STEP login_page:", json.dumps(out["steps"]["login_page"], default=str), flush=True)

    from playwright.sync_api import sync_playwright

    DEFAULT_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        ctx = pw.firefox.launch_persistent_context(
            user_data_dir=str(DEFAULT_PROFILE_DIR), headless=True,
            viewport={"width": 1400, "height": 1000},
            firefox_user_prefs={"gfx.webrender.enabled": False, "gfx.webrender.all": False},
        )
        login = cloud_login(ctx)
        out["steps"]["auto_login"] = login
        print("STEP auto_login:", json.dumps(login, default=str), flush=True)
        cap = cloud_capture(ctx, date)
        ctx.close()
    out["steps"]["index_capture"] = cap
    print("STEP index_capture:", json.dumps(cap, default=str), flush=True)

    ok = (
        out["steps"]["auto_login"].get("status") == "PASS"
        and all(v.get("kb", 0) >= 50 and not v.get("error") for v in cap.values())
        and any(v.get("race_urls_today", 0) + v.get("race_urls_tomorrow", 0) > 0 for v in cap.values())
    )
    out["verdict"] = "PASS" if ok else "FAIL"
    print(json.dumps(out, indent=2, default=str), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
