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

## פלט
בתיקייה `reports/<תאריך_שעה>/`:
- `report.html`: דוח ויזואלי בעברית עם צילומי מסך
- `report.json`: לעיבוד אוטומטי או CI
- צילומי מסך לכל אתר

קוד היציאה הוא `1` אם לפחות אתר אחד נכשל (`FAIL`), כך שאפשר לשלב את הסקריפט ב-cron או ב-CI.

## הערות
- אתרי gov.il מוגנים ב-WAF, ולעיתים חוסמים גישה מחוץ לישראל או ממחשבי ענן. אם מתקבל `BLOCKED`, נסו להריץ מרשת ישראלית או עם `--headed`.
- בדיקות הקישורים ומילות המפתח הן "שטחיות" ולא נכנסות לטפסים שדורשים הזדהות (כמו הר הביטוח והר הכסף).
- הר הביטוח מוגן באתגר AWS WAF. הסקריפט ממתין עד שהאתגר נפתר (`--challenge-wait`, ברירת מחדל 25 שניות).
- `skip_links` ב-`sites.json` מגדיר קישורים שלא ייבדקו, למשל דפי `/sso/` שדורשים הזדהות.
- כשלים בשירותי צד-שלישי (Google Analytics, YouTube וכו') לא נחשבים תקלה באתר.
- מאחורי proxy ארגוני: `--proxy http://host:port` (ברירת המחדל נלקחת מ-`HTTPS_PROXY`).
- אם הדפדפן הותקן בנפרד: `--executable-path /path/to/chrome`.
