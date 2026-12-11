#!/usr/bin/env python3
"""
בדיקות זמינות ותקינות לאתרי רשות שוק ההון, ביטוח וחיסכון
(הר הביטוח, הר הכסף, גמל-נט, פנסיה-נט, ביטוח-נט), מבוסס Playwright.

מה נבדק בכל אתר:
  1. טעינת הדף וקוד תגובת HTTP (כולל הפניות).
  2. HTTPS ותוקף תעודת SSL (מספר ימים עד פקיעה).
  3. זמני טעינה (DOMContentLoaded / load) מול סף.
  4. כותרת הדף אינה ריקה.
  5. הופעת טקסט צפוי בדף (מילות מפתח מ-sites.json).
  6. תמיכה בעברית/RTL (lang / dir).
  7. שגיאות JavaScript בקונסול ובקשות משאבים שנכשלו.
  8. קישורים שבורים בדף הבית (עד N קישורים פנימיים).
  9. גלילה אופקית בתצוגת מובייל (אופציונלי, --mobile).
 11. בדיקות תהליכים: חיפוש קופה/קרן/מסלול והפקת דוח תשואות (flows.py, --no-flows לדילוג).
 10. זיהוי חסימת בוטים (WAF / CAPTCHA) - מסומן BLOCKED ולא FAIL.

פלט: סיכום במסוף, report.json, report.html (RTL) וצילומי מסך לתיקיית הפלט.
קוד יציאה: 0 אם אין FAIL, 1 אם יש לפחות אתר אחד שנכשל.

שימוש:
  pip install -r requirements.txt && playwright install chromium
  python check_sites.py                      # כל האתרים
  python check_sites.py --sites harb gemelnet --mobile --headed
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import socket
import ssl
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Browser, Page, TimeoutError as PWTimeout, sync_playwright

from flows import FLOW_TYPES, run_flow

HERE = Path(__file__).resolve().parent
PASS, WARN, FAIL, BLOCKED = "PASS", "WARN", "FAIL", "BLOCKED"
SEVERITY = {PASS: 0, WARN: 1, BLOCKED: 2, FAIL: 3}

BOT_BLOCK_MARKERS = [
    "request rejected", "access denied", "incapsula", "_incapsula_resource",
    "captcha", "are you a robot", "the requested url was rejected",
    "attention required", "bot detection", "awswafintegration", "token.awswaf.com",
]

# שירותי צד-שלישי (אנליטיקס) שכשל בהם אינו תקלה באתר עצמו
IGNORED_THIRD_PARTY = ("googletagmanager.com", "google-analytics.com", "doubleclick.net",
                       "facebook.net", "hotjar.com", "clarity.ms", "youtube.com", "ytimg.com")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


@dataclass
class CheckResult:
    name: str
    status: str
    details: str = ""


@dataclass
class SiteReport:
    key: str
    name: str
    url: str
    status: str = PASS
    final_url: str = ""
    http_status: int | None = None
    load_ms: int | None = None
    title: str = ""
    screenshot: str = ""
    flow_screenshots: list[str] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)

    def add(self, name: str, status: str, details: str = "") -> None:
        self.checks.append(CheckResult(name, status, details))
        if SEVERITY[status] > SEVERITY[self.status]:
            self.status = status


# --------------------------------------------------------------------------- #
# בדיקות בודדות
# --------------------------------------------------------------------------- #
def check_ssl_from_browser(report: SiteReport, response, min_days: int) -> bool:
    """בדיקת התעודה כפי שהדפדפן ראה אותה (עובד גם מאחורי proxy)."""
    try:
        sd = response.security_details() if response else None
    except Exception:  # noqa: BLE001
        sd = None
    if not sd or not sd.get("validTo"):
        return False
    expires = dt.datetime.fromtimestamp(sd["validTo"], tz=dt.timezone.utc)
    days = (expires - dt.datetime.now(dt.timezone.utc)).days
    msg = (f"בתוקף עד {expires:%Y-%m-%d} ({days} ימים), נושא: {sd.get('subjectName')}, "
           f"מנפיק: {sd.get('issuer')}, {sd.get('protocol')}")
    report.add("תעודת SSL", WARN if days < min_days else PASS, msg)
    return True


def check_ssl(report: SiteReport, url: str, min_days: int, timeout: float) -> None:
    """גיבוי: חיבור TLS ישיר (כשאין proxy)."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        report.add("HTTPS", FAIL, f"האתר אינו מוגש ב-HTTPS ({url})")
        return
    host, port = parsed.hostname, parsed.port or 443
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert()
        expires = dt.datetime.fromtimestamp(
            ssl.cert_time_to_seconds(cert["notAfter"]), tz=dt.timezone.utc
        )
        days = (expires - dt.datetime.now(dt.timezone.utc)).days
        issuer = dict(x[0] for x in cert.get("issuer", ())).get("organizationName", "?")
        msg = f"בתוקף עד {expires:%Y-%m-%d} ({days} ימים), מנפיק: {issuer}"
        report.add("תעודת SSL", WARN if days < min_days else PASS, msg)
    except ssl.SSLCertVerificationError as e:
        report.add("תעודת SSL", FAIL, f"אימות תעודה נכשל: {e.verify_message}")
    except Exception as e:  # noqa: BLE001
        report.add("תעודת SSL", WARN, f"לא ניתן לבדוק תעודה: {e}")


def navigate(page: Page, url: str, timeout_ms: int, retries: int):
    last_err: Exception | None = None
    for attempt in range(1, retries + 2):
        try:
            return page.goto(url, wait_until="load", timeout=timeout_ms)
        except Exception as e:  # noqa: BLE001
            last_err = e
            if attempt <= retries:
                time.sleep(2 * attempt)
    raise last_err  # type: ignore[misc]


def detect_bot_block(page: Page, http_status: int | None) -> str | None:
    try:
        text = (page.content() or "").lower()
    except Exception:  # noqa: BLE001
        return None
    for marker in BOT_BLOCK_MARKERS:
        if marker in text:
            return marker
    if http_status in (403, 429):
        return f"HTTP {http_status}"
    return None


def check_timing(report: SiteReport, page: Page, max_ms: int) -> None:
    timing = page.evaluate(
        """() => {
            const n = performance.getEntriesByType('navigation')[0];
            if (!n) return null;
            return {dcl: Math.round(n.domContentLoadedEventEnd),
                    load: Math.round(n.loadEventEnd || n.duration),
                    ttfb: Math.round(n.responseStart)};
        }"""
    )
    if not timing:
        report.add("זמני טעינה", WARN, "Navigation Timing לא זמין")
        return
    report.load_ms = timing["load"]
    msg = f"TTFB {timing['ttfb']}ms, DOMContentLoaded {timing['dcl']}ms, load {timing['load']}ms (סף {max_ms}ms)"
    report.add("זמני טעינה", WARN if timing["load"] > max_ms else PASS, msg)


def check_content(report: SiteReport, page: Page, expected: list[str]) -> None:
    report.title = page.title().strip()
    report.add("כותרת דף", PASS if report.title else WARN, report.title or "כותרת ריקה")

    body_text = page.inner_text("body") if page.query_selector("body") else ""
    if expected:
        found = [t for t in expected if t in body_text or t in report.title]
        if found:
            report.add("טקסט צפוי", PASS, "נמצא: " + ", ".join(found))
        else:
            report.add("טקסט צפוי", FAIL, "לא נמצא אף אחד מ: " + ", ".join(expected))

    if len(body_text.strip()) < 50:
        # SPA שעדיין לא רינדר, או דף ריק
        report.add("תוכן הדף", WARN, f"מעט מאוד טקסט בדף ({len(body_text.strip())} תווים)")

    lang_dir = page.evaluate(
        """() => ({lang: document.documentElement.lang || '',
                   dir: document.documentElement.dir || document.body?.dir ||
                        getComputedStyle(document.body).direction || ''})"""
    )
    ok = lang_dir["lang"].lower().startswith("he") or lang_dir["dir"].lower() == "rtl"
    report.add("עברית / RTL", PASS if ok else WARN, f"lang='{lang_dir['lang']}', dir='{lang_dir['dir']}'")


def check_links(report: SiteReport, page: Page, max_links: int, timeout_ms: int,
                skip_patterns: list[str] | None = None) -> None:
    if max_links <= 0:
        return
    base_host = urlparse(page.url).hostname
    hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
    links: list[str] = []
    for h in hrefs:
        if not h or h.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absolute = urljoin(page.url, h).split("#")[0]
        if any(pat in absolute for pat in (skip_patterns or [])):
            continue  # למשל דפים שדורשים הזדהות
        if urlparse(absolute).hostname == base_host and absolute not in links:
            links.append(absolute)
    links = links[:max_links]
    if not links:
        report.add("קישורים פנימיים", WARN, "לא נמצאו קישורים פנימיים בדף")
        return

    broken = []
    req = page.context.request
    for link in links:
        try:
            r = req.get(link, timeout=timeout_ms, max_redirects=5)
            if r.status >= 400:
                broken.append(f"{link} → {r.status}")
        except Exception as e:  # noqa: BLE001
            broken.append(f"{link} → {str(e).splitlines()[0][:80]}")
    if broken:
        report.add("קישורים פנימיים", WARN, f"{len(broken)}/{len(links)} שבורים: " + "; ".join(broken[:10]))
    else:
        report.add("קישורים פנימיים", PASS, f"{len(links)} קישורים נבדקו, כולם תקינים")


def check_mobile(report: SiteReport, browser: Browser, url: str, timeout_ms: int, out_dir: Path) -> None:
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
        device_scale_factor=2, locale="he-IL", user_agent=USER_AGENT + " Mobile",
    )
    try:
        page = ctx.new_page()
        page.goto(url, wait_until="load", timeout=timeout_ms)
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        shot = out_dir / f"{report.key}_mobile.png"
        page.screenshot(path=str(shot), full_page=False)
        report.add("תצוגת מובייל", WARN if overflow > 5 else PASS,
                   f"גלילה אופקית: {overflow}px (צילום: {shot.name})")
    except Exception as e:  # noqa: BLE001
        report.add("תצוגת מובייל", WARN, f"שגיאה: {e}")
    finally:
        ctx.close()


# --------------------------------------------------------------------------- #
# הרצה לאתר
# --------------------------------------------------------------------------- #
def run_site(browser: Browser, key: str, cfg: dict, args, out_dir: Path) -> SiteReport:
    report = SiteReport(key=key, name=cfg.get("name", key), url=cfg["url"])
    timeout_ms = args.timeout * 1000

    if urlparse(cfg["url"]).scheme != "https":
        report.add("HTTPS", FAIL, f"האתר אינו מוגש ב-HTTPS ({cfg['url']})")

    ctx = browser.new_context(
        locale="he-IL", user_agent=USER_AGENT, ignore_https_errors=False,
        viewport={"width": 1366, "height": 900},
    )
    page = ctx.new_page()
    console_errors: list[str] = []
    failed_requests: list[str] = []
    page.on("pageerror", lambda e: console_errors.append(f"pageerror: {str(e)[:200]}"))
    def first_party(u: str) -> bool:
        return not any(h in (urlparse(u).hostname or "") for h in IGNORED_THIRD_PARTY)

    def on_console(m) -> None:
        if m.type != "error":
            return
        if not first_party((m.location or {}).get("url", "")):
            return
        if m.text.startswith("Failed to load resource"):
            return  # מכוסה בבדיקת "משאבים שנכשלו" (שמסננת צד-שלישי)
        console_errors.append(m.text[:200])

    page.on("console", on_console)
    page.on("requestfailed", lambda r: first_party(r.url) and failed_requests.append(f"{r.url[:120]} ({r.failure})"))
    page.on("response", lambda r: r.status >= 400 and first_party(r.url) and failed_requests.append(f"{r.url[:120]} → {r.status}"))

    try:
        t0 = time.monotonic()
        response = navigate(page, cfg["url"], timeout_ms, args.retries)
        elapsed = int((time.monotonic() - t0) * 1000)
        report.final_url = page.url
        report.http_status = response.status if response else None
        if urlparse(page.url).scheme == "https" and not check_ssl_from_browser(report, response, args.ssl_days):
            if not args.proxy:
                check_ssl(report, page.url, args.ssl_days, args.timeout)

        if response is None or response.status >= 400:
            report.add("טעינת דף", FAIL, f"HTTP {report.http_status} ({elapsed}ms)")
        else:
            redirect = f" ← הופנה אל {page.url}" if page.url.rstrip("/") != cfg["url"].rstrip("/") else ""
            report.add("טעינת דף", PASS, f"HTTP {response.status} ({elapsed}ms){redirect}")

        blocked = detect_bot_block(page, report.http_status)
        if blocked in ("awswafintegration", "token.awswaf.com", "captcha"):
            # אתגר JavaScript (למשל AWS WAF): ממתינים שייפתר והדף ייטען מחדש
            deadline = time.monotonic() + args.challenge_wait
            while blocked and time.monotonic() < deadline:
                try:
                    page.wait_for_load_state("load", timeout=5000)
                except PWTimeout:
                    pass
                time.sleep(2)
                blocked = detect_bot_block(page, None)
            if not blocked:
                report.add("אתגר WAF", PASS, "אתגר JavaScript נפתר והדף נטען")
        if blocked:
            # חסימת WAF אינה תקלה באתר - נסמן BLOCKED במקום FAIL
            for c in report.checks:
                if c.name == "טעינת דף" and c.status == FAIL:
                    c.status = BLOCKED
            report.status = max((c.status for c in report.checks), key=SEVERITY.get, default=PASS)
            report.add("חסימת בוטים", BLOCKED,
                       f"נראה שה-WAF חסם את הבדיקה (סימן: {blocked}). נסו --headed או הרצה מרשת ישראלית.")
        else:
            # המתנה קצרה לרינדור אפליקציות SPA
            try:
                page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 15000))
            except PWTimeout:
                pass
            check_timing(report, page, args.max_load_ms)
            check_content(report, page, cfg.get("expected_text", []))
            check_links(report, page, args.max_links, timeout_ms, cfg.get("skip_links"))

        shot = out_dir / f"{key}.png"
        page.screenshot(path=str(shot), full_page=True)
        report.screenshot = shot.name

        if console_errors:
            report.add("שגיאות קונסול", WARN, f"{len(console_errors)}: " + " | ".join(console_errors[:5]))
        else:
            report.add("שגיאות קונסול", PASS, "אין")
        if failed_requests:
            report.add("משאבים שנכשלו", WARN, f"{len(failed_requests)}: " + " | ".join(failed_requests[:5]))
        else:
            report.add("משאבים שנכשלו", PASS, "אין")

        if args.mobile and not blocked:
            check_mobile(report, browser, cfg["url"], timeout_ms, out_dir)

    except Exception as e:  # noqa: BLE001
        report.add("טעינת דף", FAIL, f"{type(e).__name__}: {str(e).splitlines()[0][:300]}")
        try:
            shot = out_dir / f"{key}_error.png"
            page.screenshot(path=str(shot))
            report.screenshot = shot.name
        except Exception:  # noqa: BLE001
            pass
    finally:
        ctx.close()

    if not args.no_flows and report.status != BLOCKED and report.http_status and report.http_status < 400:
        run_site_flows(browser, report, cfg, args, out_dir)
    return report


def run_site_flows(browser: Browser, report: SiteReport, cfg: dict, args, out_dir: Path) -> None:
    for i, flow in enumerate(cfg.get("flows", []), 1):
        if flow.get("type") not in FLOW_TYPES:
            report.add("תהליך", WARN, f"סוג תהליך לא מוכר: {flow.get('type')}")
            continue
        print(f"   ↳ תהליך: {FLOW_TYPES[flow['type']][0]} ({flow.get('fund_id')}) ...", flush=True)
        ctx = browser.new_context(locale="he-IL", user_agent=USER_AGENT, viewport={"width": 1600, "height": 1000})
        ctx.set_default_timeout(args.timeout * 1000)
        try:
            shot = out_dir / f"{report.key}_flow{i}.png"
            res = run_flow(ctx.new_page(), cfg["url"], flow, args.flow_timeout, str(shot))
            report.add(f"תהליך: {res.name}", PASS if res.ok else FAIL, res.details)
            if res.screenshot:
                report.flow_screenshots.append(shot.name)
        finally:
            ctx.close()


# --------------------------------------------------------------------------- #
# דוחות
# --------------------------------------------------------------------------- #
COLORS = {PASS: "#1a7f37", WARN: "#9a6700", FAIL: "#cf222e", BLOCKED: "#6e40c9"}
ICONS = {PASS: "✔", WARN: "⚠", FAIL: "✘", BLOCKED: "⛔"}


def print_summary(reports: list[SiteReport]) -> None:
    print("\n" + "=" * 70)
    for r in reports:
        print(f"{ICONS[r.status]} [{r.status:7}] {r.name} - {r.url}")
        for c in r.checks:
            if c.status != PASS:
                print(f"      {ICONS[c.status]} {c.name}: {c.details}")
    print("=" * 70)


def write_html(reports: list[SiteReport], path: Path, started: str) -> None:
    esc = html.escape
    rows = []
    for r in reports:
        checks = "".join(
            f"<tr><td style='color:{COLORS[c.status]}'>{ICONS[c.status]} {c.status}</td>"
            f"<td>{esc(c.name)}</td><td>{esc(c.details)}</td></tr>" for c in r.checks
        )
        img = "".join(f"<a href='{esc(s)}'><img src='{esc(s)}'></a>"
                      for s in ([r.screenshot] if r.screenshot else []) + r.flow_screenshots)
        rows.append(f"""
        <section>
          <h2><span class="badge" style="background:{COLORS[r.status]}">{r.status}</span>
              {esc(r.name)} <a href="{esc(r.url)}" dir="ltr">{esc(r.url)}</a></h2>
          <p>HTTP: {r.http_status} · זמן טעינה: {r.load_ms or '-'}ms · כותרת: {esc(r.title)}</p>
          <div class="grid"><table><tr><th>סטטוס</th><th>בדיקה</th><th>פרטים</th></tr>{checks}</table>{img}</div>
        </section>""")
    path.write_text(f"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><title>דוח בדיקות אתרי רשות שוק ההון</title>
<style>
 body{{font-family:Arial,sans-serif;margin:24px;background:#f6f8fa;color:#1f2328}}
 section{{background:#fff;border:1px solid #d0d7de;border-radius:8px;padding:16px;margin-bottom:16px}}
 .badge{{color:#fff;border-radius:4px;padding:2px 8px;font-size:14px}}
 table{{border-collapse:collapse;width:100%}} td,th{{border-bottom:1px solid #eee;padding:6px;text-align:right;vertical-align:top}}
 .grid{{display:grid;grid-template-columns:1fr 260px;gap:16px}} img{{width:260px;border:1px solid #ccc;display:block;margin-bottom:8px}}
 h2 a{{font-size:14px;font-weight:normal}}
</style></head><body>
<h1>דוח בדיקות אתרי רשות שוק ההון</h1><p>הורץ ב-{esc(started)}</p>
{''.join(rows)}
</body></html>""", encoding="utf-8")


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="בדיקות לאתרי רשות שוק ההון (Playwright)")
    ap.add_argument("--config", default=str(HERE / "sites.json"), help="קובץ הגדרות אתרים")
    ap.add_argument("--sites", nargs="*", help="מפתחות אתרים להרצה (ברירת מחדל: כולם)")
    ap.add_argument("--output", default=str(HERE / "reports"), help="תיקיית פלט")
    ap.add_argument("--headed", action="store_true", help="הרצה עם חלון דפדפן גלוי")
    ap.add_argument("--mobile", action="store_true", help="בדיקת תצוגת מובייל נוספת")
    ap.add_argument("--no-flows", action="store_true", help="דילוג על בדיקות התהליכים (חיפוש קופה וכו')")
    ap.add_argument("--flow-timeout", type=int, default=90, help="זמן מקסימלי להפקת דוח בתהליך, בשניות")
    ap.add_argument("--timeout", type=int, default=45, help="timeout לטעינה בשניות")
    ap.add_argument("--retries", type=int, default=1, help="ניסיונות חוזרים לטעינה")
    ap.add_argument("--max-load-ms", type=int, default=8000, help="סף אזהרה לזמן טעינה")
    ap.add_argument("--max-links", type=int, default=15, help="מס' קישורים פנימיים לבדיקה (0 לביטול)")
    ap.add_argument("--ssl-days", type=int, default=21, help="אזהרה אם התעודה פגה בפחות מ-N ימים")
    ap.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="chromium")
    ap.add_argument("--challenge-wait", type=int, default=25,
                    help="שניות המתנה לפתרון אתגר WAF/JS לפני סימון BLOCKED")
    ap.add_argument("--proxy", default=os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"),
                    help="שרת proxy, למשל http://host:port (ברירת מחדל: HTTPS_PROXY)")
    ap.add_argument("--executable-path", help="נתיב לקובץ הדפדפן (אם לא משתמשים בדפדפן של playwright install)")
    args = ap.parse_args()

    sites: dict = json.loads(Path(args.config).read_text(encoding="utf-8"))
    if args.sites:
        unknown = set(args.sites) - set(sites)
        if unknown:
            ap.error(f"אתרים לא מוכרים: {', '.join(unknown)}. זמינים: {', '.join(sites)}")
        sites = {k: sites[k] for k in args.sites}

    started = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out_dir = Path(args.output) / dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    reports: list[SiteReport] = []
    with sync_playwright() as p:
        browser = getattr(p, args.browser).launch(
            headless=not args.headed, executable_path=args.executable_path,
            proxy={"server": args.proxy} if args.proxy else None
        )
        try:
            for key, cfg in sites.items():
                print(f"→ בודק {cfg.get('name', key)} ({cfg['url']}) ...", flush=True)
                reports.append(run_site(browser, key, cfg, args, out_dir))
        finally:
            browser.close()

    (out_dir / "report.json").write_text(
        json.dumps([asdict(r) for r in reports], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_html(reports, out_dir / "report.html", started)
    print_summary(reports)
    print(f"דוחות וצילומי מסך: {out_dir}")
    return 1 if any(r.status == FAIL for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
