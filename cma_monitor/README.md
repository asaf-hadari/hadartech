# בדיקות אתרי רשות שוק ההון (Playwright)

סקריפט Python שבודק את האתרים:

| מפתח | אתר | כתובת |
|---|---|---|
| `harb` | הר הביטוח | https://harb.cma.gov.il/ |
| `har_hakesef` | הר הכסף | https://itur.mof.gov.il/ |
| `gemelnet` | גמל-נט | https://gemelnet.cma.gov.il/ |
| `pensyanet` | פנסיה-נט | https://pensyanet.cma.gov.il/ |
| `bituachnet` | ביטוח-נט | https://bituachnet.cma.gov.il/ |

## התקנה
```bash
pip install -r requirements.txt
playwright install chromium
```

## הרצה
```bash
python check_sites.py                          # כל האתרים
python check_sites.py --sites harb gemelnet    # אתרים נבחרים
python check_sites.py --mobile --headed        # כולל מובייל, עם חלון דפדפן
python check_sites.py --help                   # כל האפשרויות
```

## מה נבדק
1. טעינת הדף וקוד HTTP (כולל הפניות)
2. HTTPS ותוקף תעודת SSL (אזהרה מתחת ל-21 יום)
3. זמני טעינה: TTFB, DOMContentLoaded ו-load, מול סף (ברירת מחדל 8 שניות)
4. כותרת הדף
5. טקסט צפוי בדף (מוגדר ב-`sites.json`)
6. עברית / RTL
7. שגיאות JavaScript ומשאבים שנכשלו (4xx/5xx)
8. קישורים פנימיים שבורים בדף הבית
9. תצוגת מובייל: גלילה אופקית (עם `--mobile`)
10. זיהוי חסימת WAF/CAPTCHA, שמסומנת `BLOCKED` ולא `FAIL`
11. בדיקות תהליכים (ראו למטה)

## בדיקות תהליכים (`flows.py`)
הסקריפט מדמה משתמש אמיתי: בוחר קופה, קרן או מסלול לפי מספר, מפיק דוח תשואות,
ובודק שבדוח יש שורה של אותה קופה עם ערכי תשואה.

| אתר | תהליך | ברירת מחדל |
|---|---|---|
| גמל-נט | סינון הרשימה לפי שם → בחירת קופה → "הצג דוח" | קופה 154, הראל השתלמות כללי |
| פנסיה-נט | בחירת קרן → "הצג דוח" | קרן 162, מגדל מקפת אישית |
| ביטוח-נט | בחירת מסלול → "הצג דוח" | מסלול 88, הראל מסלול כללי |

התהליך נכשל (`FAIL`) כשהקופה לא נמצאת ברשימה, כשהדוח חוזר עם "אין נתונים לתחום המבוקש", או כשהשורה לא מופיעה תוך `--flow-timeout` שניות (ברירת מחדל 90).

כדי להחליף קופה או להוסיף תהליך, עורכים את `flows` ב-`sites.json`:
```json
"flows": [
  {"type": "gemelnet_fund_report", "fund_id": "154", "fund_name": "הראל השתלמות כללי"},
  {"type": "gemelnet_fund_report", "fund_id": "103", "fund_name": "מיטב גמל לבני 50 עד 60"}
]
```
סוגי התהליכים: `gemelnet_fund_report`, `pensyanet_fund_report`, `bituachnet_policy_report`.
`fund_name` צריך להופיע בשם הקופה בדוח. כדי לדלג על התהליכים: `--no-flows`.

הר הביטוח והר הכסף דורשים הזדהות עם תעודת זהות וקוד SMS, ולכן אין להם בדיקות תהליכים.

## פלט
בתיקייה `reports/<תאריך_שעה>/`:
- `report.html`: דוח ויזואלי בעברית עם צילומי מסך
- `report.json`: לעיבוד אוטומטי או CI
- צילומי מסך לכל אתר

קוד היציאה הוא `1` אם לפחות אתר אחד נכשל (`FAIL`), כך שאפשר לשלב את הסקריפט ב-cron או ב-CI.

## הערות
- אתרי gov.il מוגנים ב-WAF, ולעיתים חוסמים גישה מחוץ לישראל או ממחשבי ענן. אם מתקבל `BLOCKED`, נסו להריץ מרשת ישראלית או עם `--headed`.
- פנסיה-נט טוען את רכיבי הטופס מ-`kendo.cdn.telerik.com`. אם הגישה אליו חסומה, תהליך פנסיה-נט ייכשל עם הודעה מתאימה.
- הר הביטוח מוגן באתגר AWS WAF. הסקריפט ממתין עד שהאתגר נפתר (`--challenge-wait`, ברירת מחדל 25 שניות).
- `skip_links` ב-`sites.json` מגדיר קישורים שלא ייבדקו, למשל דפי `/sso/` שדורשים הזדהות.
- כשלים בשירותי צד-שלישי (Google Analytics, YouTube וכו') לא נחשבים תקלה באתר.
- מאחורי proxy ארגוני: `--proxy http://host:port` (ברירת המחדל נלקחת מ-`HTTPS_PROXY`).
- אם הדפדפן הותקן בנפרד: `--executable-path /path/to/chrome`.
