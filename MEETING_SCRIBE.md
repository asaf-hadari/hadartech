<div dir="rtl">

# מתמלל ישיבות (Meeting Scribe)

אפליקציה ארגונית ששולחת בוט לישיבה מקוונת לפי קישור, מתמללת לפי דוברים, מסכמת עם Claude
(תקציר, נושאים, החלטות, **משימות לביצוע** עם אחראי ומועד, שאלות פתוחות), שומרת את הקבצים בתיקיה
שהמזמין בחר, ושולחת לו מייל בסיום הישיבה עם הסיכום וקישור לתיקיה.

## איך זה עובד

```
טופס הזמנה ──► Recall.ai: בוט מצטרף (Zoom / Teams / Meet / Webex)
                    │  webhook: bot.done
                    ▼
            תמלול אסינכרוני בעברית (לפי דוברים – שמות מתוך הישיבה)
                    │  webhook: transcript.done
                    ▼
     Claude: סיכום + החלטות + משימות ──► קבצי Word/TXT/JSON ──► תיקיית היעד
                    │
                    ▼
        מייל למזמין: סיכום, טבלת משימות, קישור לתיקיה, קובץ הסיכום מצורף
```

אם webhook לא מגיע (למשל השרת היה למטה), סקר רקע (`POLL_INTERVAL_SECONDS`) משלים את התהליך.
עיבוד כפול לא יקרה – מעברי סטטוס אטומיים.

## קבצים שנשמרים בתיקיה
| קובץ | תוכן |
|---|---|
| `<תאריך>_<נושא>_סיכום.docx` | סיכום מעוצב מימין לשמאל, כולל טבלת משימות |
| `<תאריך>_<נושא>_תמלול.docx` | תמלול מלא: `[שעה] דובר: טקסט` |
| `..._transcript.txt` | אותו תמלול כטקסט |
| `..._raw.json` | נתונים גולמיים (סיכום + תמלול ברמת מילה) |

## הגדרה ב-Google Workspace (Google Meet + Drive + Gmail)

ברירת המחדל: ישיבות ב-**Google Meet**, שמירה ב-**Google Drive**, ומייל דרך **Gmail**, עם חשבון שירות אחד.

1. **Google Cloud Console:** פרויקט חדש → להפעיל את *Google Drive API* ו-*Gmail API* → ליצור *Service Account* ולהוריד מפתח JSON
   (`GOOGLE_SERVICE_ACCOUNT_FILE`).
2. **Admin Console** (מנהל Workspace): *Security → API controls → Domain-wide delegation* → להוסיף את ה-Client ID של חשבון השירות עם הסקופים:
   `https://www.googleapis.com/auth/drive,https://www.googleapis.com/auth/gmail.send`
3. ליצור משתמש/תיבה כמו `meeting-scribe@example.co.il` ולהגדיר אותה ב-`GOOGLE_IMPERSONATE_USER` וב-`MAIL_FROM`.
   הקבצים יהיו בבעלות המשתמש הזה, והמיילים יישלחו ממנו.
   *(לחשבון שירות אין נפח אחסון משלו, ולכן בלי התחזות הוא יכול לשמור רק בתוך Shared Drive.)*
4. **בחירת התיקיה על ידי המזמין**, באחת משתי דרכים:
   - **הדבקת קישור לתיקיה ב-Drive.** צריך לשתף את התיקיה עם `meeting-scribe@...` כ*עורך*, והאפליקציה בודקת את ההרשאה כבר בשליחת הטופס.
   - **נתיב** כמו `הנהלה/2026/ישיבות צוות`. התיקיות נוצרות תחת `GDRIVE_ROOT_FOLDER_ID`, למשל Shared Drive של הארגון.
5. בסיום הישיבה התיקיה משותפת עם המזמין (`GDRIVE_SHARE_WITH_REQUESTER`), כך שהקישור במייל נפתח לו.
   קבצי ה-Word נשמרים כ-Google Docs (`GDRIVE_CONVERT_TO_GOOGLE_DOCS`).

### Google Meet – שימו לב
- הבוט נכנס כאורח ומבקש להצטרף, ומארח הישיבה צריך לאשר אותו.
- אם בהגדרות ה-Workspace מותרת הצטרפות **רק למשתמשי הארגון**, הבוט ייחסם. במקרה כזה אפשר:
  - להגדיר ב-Recall.ai בוט מחובר לחשבון Google של הארגון (Google Login), או
  - לאפשר אורחים בישיבות הרלוונטיות.
- שמות הדוברים נלקחים מהשמות שמוצגים ב-Meet.

## יעדי שמירה (`STORAGE_BACKEND`)
- **local** – דיסק או שיתוף רשת מחובר (SMB/NFS). המזמין מזין תת-תיקיה יחסית ל-`LOCAL_STORAGE_ROOT`;
  `LOCAL_LINK_BASE` קובע את הקישור שבמייל (למשל `\\fileserver\meetings`).
- **sharepoint** – ספריית מסמכים ב-SharePoint/OneDrive דרך Microsoft Graph (אפליקציה ב-Entra ID עם `Files.ReadWrite.All`).
- **gdrive** (ברירת מחדל) – Google Drive, ראו ההגדרה למעלה.

בנתיבים, ניסיונות לצאת מתיקיית הבסיס (`..`) נחסמים.

## מייל (`MAIL_BACKEND`)
`gmail` (ברירת מחדל – Gmail API עם אותו חשבון שירות), `smtp`, `graph` (Microsoft 365), או `console` לפיתוח.

## התקנה והרצה
```bash
pip install -r requirements.txt
cp .env.example .env      # למלא מפתחות
uvicorn meeting_scribe.main:create_app --factory --host 0.0.0.0 --port 8000
```
או ב-Docker:
```bash
docker build -t meeting-scribe .
docker run -p 8000:8000 --env-file .env -v scribe-data:/data -v /path/to/secrets:/secrets:ro meeting-scribe
```

ב-Recall.ai: להגדיר webhook לכתובת `https://<PUBLIC_BASE_URL>/webhooks/recall` עם האירועים
`bot.*` ו-`transcript.done` / `transcript.failed`, ולהעתיק את ה-Signing secret ל-`RECALL_WEBHOOK_SECRET`.

בדיקות: `pip install -r requirements-dev.txt && pytest`

## API
| | |
|---|---|
| `POST /api/jobs` | `{meeting_url, requester_email, folder, title?, requester_name?, join_at?}` |
| `GET /api/jobs`, `GET /api/jobs/{id}` | סטטוס: scheduled → in_call → transcribing → processing → completed / failed |
| `POST /api/jobs/{id}/cancel` | ביטול בוט מתוזמן / הוצאתו מהישיבה |
| `POST /webhooks/recall` | אירועי Recall (חתימת Svix נבדקת) |

## לפני עלייה לאוויר
- **הסכמה ופרטיות** – הבוט מופיע בישיבה בשם `BOT_NAME`; יש לוודא שהמשתתפים יודעים שהישיבה מוקלטת
  ושיש מדיניות שמירת מידע (Recall מאפשר למחוק הקלטות אחרי העיבוד).
- **הזדהות** – לאפליקציה אין כניסה משתמשים משלה; יש להציב אותה מאחורי SSO של הארגון
  (למשל Entra ID Application Proxy / oauth2-proxy). `ALLOWED_EMAIL_DOMAINS` מגביל רק את כתובת היעד.
- **Teams** – בארגונים מסוימים בוטים חיצוניים ממתינים בלובי; יש לאשר אותם או לשנות את מדיניות הלובי.
- מבני ה-API של Recall.ai מרוכזים ב-`meeting_scribe/recall.py` – כדאי לאמת מול התיעוד העדכני בהתקנה הראשונה.

</div>
