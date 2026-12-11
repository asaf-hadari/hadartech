"""
בדיקות תהליכים (End-to-End) לאתרי ההשוואה של רשות שוק ההון.

כל תהליך מדמה משתמש אמיתי: בוחר קופה/קרן/פוליסה לפי מספר, מפיק דוח תשואות,
ומוודא שבדוח מופיעה שורה של אותה קופה עם נתוני תשואה (אחוזים).

התהליכים מוגדרים ב-sites.json תחת "flows", למשל:
    "flows": [{"type": "gemelnet_fund_report", "fund_id": "154", "fund_name": "הראל השתלמות כללי"}]

כל פונקציית תהליך מחזירה FlowResult ומקבלת Page חדש (בהקשר דפדפן נקי).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable

from playwright.sync_api import Page, TimeoutError as PWTimeout

NO_DATA_MARKERS = ("אין נתונים לתחום המבוקש", "אין נתונים להצגה", "לא נמצאו נתונים")

# מאתר את השורה הפנימית ביותר בטבלה שמכילה את מספר הקופה + שמה + לפחות ערך אחוז אחד.
# שורות שמכילות רשימות בחירה (select) או טבלאות מקוננות מדולגות כדי לא לזהות את הטופס עצמו.
FIND_ROW_JS = r"""
([id, name]) => {
  const idRe = new RegExp('(^|[^0-9])' + id + '([^0-9]|$)');
  const pct = /^-?\d[\d,]*(\.\d+)?%$/;
  const rows = [...document.querySelectorAll('tr')]
      .filter(tr => !tr.querySelector('tr, select, input'));
  for (const tr of rows) {
    const cells = [...tr.cells].map(c => c.innerText.replace(/\s+/g, ' ').trim()).filter(Boolean);
    const text = cells.join(' | ');
    if (text.includes(name) && cells.some(c => idRe.test(c)) && cells.some(c => pct.test(c)))
      return cells;
  }
  return null;
}
"""


@dataclass
class FlowResult:
    name: str
    ok: bool
    details: str
    duration_ms: int = 0
    row: list[str] = field(default_factory=list)
    screenshot: str = ""


class FlowError(Exception):
    pass


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _poll_report(page: Page, fund_id: str, fund_name: str, timeout_s: float) -> list[str]:
    """ממתין עד שהדוח (בדף עצמו או ב-iframe של ReportViewer) מכיל את שורת הקופה,
    או מזהה הודעת 'אין נתונים'."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for target in [page.main_frame, *[f for f in page.frames if f != page.main_frame]]:
            try:
                row = target.evaluate(FIND_ROW_JS, [fund_id, fund_name])
                if row:
                    return row
                body = target.inner_text("body")
            except Exception:  # noqa: BLE001  - הדף באמצע רענון/postback
                continue
            for marker in NO_DATA_MARKERS:
                if marker in body:
                    raise FlowError(f"הדוח הוחזר ללא נתונים: '{marker}'")
        time.sleep(1.5)
    raise FlowError(f"שורת הקופה {fund_id} ({fund_name}) לא הופיעה בדוח תוך {int(timeout_s)} שניות")


def _summarize(row: list[str]) -> str:
    pcts = [c for c in row if c.endswith("%")]
    return "ערכי תשואה בשורה: " + ", ".join(pcts[:6]) if pcts else ""


# --------------------------------------------------------------------------- #
# גמל-נט: סינון רשימה → בחירת קופה → הצג דוח
# --------------------------------------------------------------------------- #
def gemelnet_fund_report(page: Page, base_url: str, flow: dict, timeout_s: float) -> list[str]:
    fid, fname = str(flow["fund_id"]), flow["fund_name"]
    page.goto(base_url, wait_until="load")
    page.click("#knisa")  # "כניסה למערכת"
    page.wait_for_selector("#selActiveKupot")

    # סינון הרשימה לפי טקסט (Enter מבצע postback)
    page.fill("#txtFilterKupot", flow.get("filter_text", fname))
    page.press("#txtFilterKupot", "Enter")
    page.wait_for_load_state("load")
    page.wait_for_selector("#selActiveKupot")
    values = page.eval_on_selector("#selActiveKupot", "s => [...s.options].map(o => o.value)")
    if fid not in values:
        raise FlowError(f"הקופה {fid} לא נמצאה ברשימה אחרי סינון ({len(values)} פריטים)")

    page.select_option("#selActiveKupot", fid)
    page.click("#btnAdd")
    page.wait_for_function(
        "id => [...document.querySelectorAll('#selSelectedKupot option')].some(o => o.value === id)",
        arg=fid, timeout=15000,
    )
    page.click("#cbDisplay")  # "הצג דוח"
    return _poll_report(page, fid, fname, timeout_s)


# --------------------------------------------------------------------------- #
# ביטוח-נט: בחירת פוליסה/מסלול → הצג דוח
# --------------------------------------------------------------------------- #
def bituachnet_policy_report(page: Page, base_url: str, flow: dict, timeout_s: float) -> list[str]:
    fid, fname = str(flow["fund_id"]), flow["fund_name"]
    page.goto(base_url, wait_until="load")
    page.click("#knisa")
    page.wait_for_selector("#output")

    options = page.eval_on_selector(
        "#output", "s => [...s.options].map(o => [o.value, o.text.replace(/\\u00a0/g, ' ').trim()])"
    )
    match = [v for v, t in options if t.startswith(fid + " ")]
    if not match:
        raise FlowError(f"המסלול {fid} לא נמצא ברשימת הפוליסות ({len(options)} פריטים)")
    page.select_option("#output", match[0])
    page.click("#addone")  # postback
    try:
        page.wait_for_function(
            "v => [...(document.querySelector('#input')?.options || [])].some(o => o.value === v)",
            arg=match[0], timeout=20000,
        )
    except PWTimeout as e:
        raise FlowError("המסלול לא נוסף לרשימת הנבחרים") from e

    page.click("#cbBatzea")  # "הצג דוח"
    return _poll_report(page, fid, fname, timeout_s)


# --------------------------------------------------------------------------- #
# פנסיה-נט: בחירת קרן (Kendo MultiSelect) → הצג דוח (ReportViewer ב-iframe)
# --------------------------------------------------------------------------- #
def pensyanet_fund_report(page: Page, base_url: str, flow: dict, timeout_s: float) -> list[str]:
    fid, fname = str(flow["fund_id"]), flow["fund_name"]
    page.goto(base_url.rstrip("/") + "/Parameters/Index", wait_until="load")
    page.wait_for_selector("#funds_multi", state="attached")
    try:
        page.wait_for_function(
            "() => window.jQuery && jQuery('#funds_multi').data('kendoMultiSelect')", timeout=20000
        )
    except PWTimeout as e:
        raise FlowError("רכיב בחירת הקרנות (Kendo) לא נטען - בדקו גישה ל-kendo.cdn.telerik.com") from e

    # בחירה דרך ה-API של הרכיב: רשימת הקרנות נטענת ברכיב וירטואלי שלא נפתח באופן אמין בלחיצה
    chosen = page.evaluate(
        """id => { const w = jQuery('#funds_multi').data('kendoMultiSelect');
                   if (!w.dataSource.data().some(d => String(d.Value ?? d.value ?? d.id) === id)
                       && ![...document.querySelectorAll('#funds_multi option')].some(o => o.value === id))
                       return null;
                   w.value([id]); w.trigger('change');
                   return [...document.querySelectorAll('#funds_multi_taglist li')].map(e => e.innerText.trim()); }""",
        fid,
    )
    if not chosen:
        raise FlowError(f"הקרן {fid} לא נמצאה ברשימת הקרנות")

    page.get_by_role("button", name=re.compile("הצג דוח")).filter(visible=True).first.click()
    return _poll_report(page, fid, fname, timeout_s)


FLOW_TYPES: dict[str, tuple[str, Callable[[Page, str, dict, float], list[str]]]] = {
    "gemelnet_fund_report": ("חיפוש קופה והפקת דוח תשואות", gemelnet_fund_report),
    "bituachnet_policy_report": ("בחירת מסלול ביטוח והפקת דוח תשואות", bituachnet_policy_report),
    "pensyanet_fund_report": ("בחירת קרן פנסיה והפקת דוח תשואות", pensyanet_fund_report),
}


def run_flow(page: Page, base_url: str, flow: dict, timeout_s: float, screenshot_path: str) -> FlowResult:
    title, func = FLOW_TYPES[flow["type"]]
    label = f"{title} ({flow.get('fund_id')} {flow.get('fund_name', '')})".strip()
    t0 = time.monotonic()
    try:
        row = func(page, base_url, flow, timeout_s)
        ms = int((time.monotonic() - t0) * 1000)
        res = FlowResult(label, True, f"הדוח הופק תוך {ms / 1000:.1f} שניות. {_summarize(row)}", ms, row)
    except Exception as e:  # noqa: BLE001
        ms = int((time.monotonic() - t0) * 1000)
        msg = str(e) if isinstance(e, FlowError) else f"{type(e).__name__}: {_norm(str(e).splitlines()[0])[:250]}"
        res = FlowResult(label, False, msg, ms)
    try:
        page.screenshot(path=screenshot_path, full_page=True)
        res.screenshot = screenshot_path
    except Exception:  # noqa: BLE001
        pass
    return res
