<div dir="rtl">

# מתמלל ישיבות (Meeting Scribe)

מערכת ארגונית בפיתוח עצמי מלא, **בלי שירות חיצוני לבוטים או לתמלול**:
- הבוט שלנו מצטרף לישיבת **Google Meet** לפי קישור, מקליט אותה ומזהה מי מדבר.
- התמלול לעברית רץ על השרת שלנו (Whisper של ivrit.ai).
- Claude מסכם את הדיון: תקציר, נושאים, החלטות, **משימות לביצוע** (אחראי ומועד) ושאלות פתוחות.
- הקבצים נשמרים ב-Google Drive בתיקיה שהמזמין בחר.
- בסיום נשלח למזמין מייל עם הסיכום וקישור לתיקיה.

השירות החיצוני היחיד הוא Claude לסיכום (וכמובן Google Workspace).

## איך זה עובד

```
טופס הזמנה (קישור Meet, מייל, תיקיה, מועד)
      │   מתזמן: כשמגיע המועד מופעל תהליך בוט
      ▼
בוט (Chrome אמיתי על מסך וירטואלי Xvfb)
  • מצטרף עם מיקרופון ומצלמה כבויים, וכותב בצ'אט שהישיבה מוקלטת
  • האודיו של הישיבה ← רמקול וירטואלי (PulseAudio) ← ffmpeg ← audio.flac
  • כל 250ms קורא מהמסך מי מסומן "מדבר" ← speakers.json
  • יוצא כשכולם עזבו, כשמבטלים, או אחרי זמן מקסימלי
      ▼
Whisper (faster-whisper, מודל עברית של ivrit.ai) ← מילים עם זמנים
      ▼
התאמה: כל מילה משויכת לדובר שסומן כמדבר באותו רגע (align.py)
      ▼
Claude: סיכום ומשימות ← Word / Google Docs ← Google Drive ← מייל למזמין
```

כל בוט רץ בתהליך נפרד. לכן קריסה של Chrome לא מפילה את השרת, ובוטים ממשיכים לרוץ גם כשהאפליקציה מופעלת מחדש.

## דרישות שרת
| רכיב | הערה |
|---|---|
| Linux עם Xvfb, PulseAudio, ffmpeg ו-Chrome/Chromium | נכלל ב-Dockerfile |
| כל בוט פעיל | כ-1 ליבת CPU ו-1GB זיכרון (`MAX_CONCURRENT_BOTS`) |
| תמלול | **מומלץ מאוד GPU** (NVIDIA, 8GB ומעלה): שעת ישיבה מתומללת בכמה דקות. ב-CPU זה לוקח בערך כאורך הישיבה ויותר |
| המודל `ivrit-ai/whisper-large-v3-turbo-ct2` | יורד מ-Hugging Face בהפעלה הראשונה (כ-1.6GB) ונשמר ב-`/data/models` |

## הגדרת חשבון הבוט ב-Google
1. ליצור ב-Workspace משתמש לבוט, למשל `meeting-scribe@example.co.il`. אפשר להשתמש באותו משתמש שמשמש ל-Drive ול-Gmail.
2. להתחבר אליו פעם אחת בדפדפן של הבוט, על מחשב עם מסך:
   ```bash
   python -m meeting_scribe.bot.login /data/bot-profile
   ```
   מתחברים לחשבון וסוגרים את החלון. בכל ישיבה הבוט משתמש בעותק זמני של הפרופיל הזה (`BOT_PROFILE_DIR`).
3. **מה נותנת ההתחברות לחשבון:** בוט מחובר שייך לארגון, ולכן:
   - נכנס ישר לישיבות פנימיות, בלי לחכות לאישור.
   - לא נחסם בישיבות שפתוחות רק למשתמשי הארגון.
   
   בלי פרופיל הבוט נכנס כאורח, ומארח הישיבה צריך לאשר אותו.
4. מומלץ לבטל לחשבון הבוט אימות דו-שלבי, או להגדיר לו מדיניות מתאימה. כך Google לא יבקש להתחבר מחדש באמצע.

## כיול זיהוי הדוברים (חשוב!)
Google Meet לא מספק דרך רשמית לדעת מי מדבר. הבוט מזהה דובר לפי **הסימון הגרפי של "מדבר" על המשבצת של כל משתתף**.
Google משנה את מבנה הדף מדי פעם, ולכן כל הסלקטורים מרוכזים במקום אחד: `MeetSelectors` בקובץ `bot/meet.py`.

**בהתקנה, ובכל פעם שזיהוי הדוברים מפסיק לעבוד:**
1. מריצים:
   ```bash
   python -m meeting_scribe.bot.inspect https://meet.google.com/xxx-xxxx-xxx ./inspect
   ```
2. מדברים בישיבה ממכשיר אחר. כל 5 שניות נשמרים צילום מסך ו-HTML של משבצות המשתתפים.
3. מוצאים את האלמנט או ה-class שמופיע במשבצת **רק בזמן דיבור**, ומעדכנים את `MEET_SPEAKING_SELECTOR` (ואם צריך גם את `MEET_TILE_NAME_SELECTOR`).

אם לא זוהה אף דובר, התמלול עדיין נוצר, והטקסט יסומן "דובר לא מזוהה".

**מגבלה:** בישיבות גדולות Meet מציג רק חלק מהמשתתפים על המסך. משתתף שלא מוצג לא יזוהה כשהוא מדבר, וחלק מהקטעים יסומנו "דובר לא מזוהה".

## הגדרה ב-Google Workspace (Google Meet + Drive + Gmail)

שמירה ב-**Google Drive** ומייל דרך **Gmail**, עם חשבון שירות אחד.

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
playwright install --with-deps chromium
sudo apt install xvfb pulseaudio pulseaudio-utils ffmpeg
pulseaudio -D --exit-idle-time=-1
cp .env.example .env      # למלא מפתחות והגדרות
uvicorn meeting_scribe.main:create_app --factory --host 0.0.0.0 --port 8000
```
או ב-Docker:
```bash
docker build -t meeting-scribe .
docker run -p 8000:8000 --env-file .env -v scribe-data:/data -v /path/to/secrets:/secrets:ro meeting-scribe
```

בדיקות: `pip install -r requirements-dev.txt && pytest`.
הבדיקות כוללות הרצה מלאה של הבוט מול דף שמחקה את Google Meet: הצטרפות, הקלטת אודיו, זיהוי דוברים, הודעה בצ'אט ויציאה.

## API
| | |
|---|---|
| `POST /api/jobs` | `{meeting_url, requester_email, folder, title?, requester_name?, join_at?}` |
| `GET /api/jobs`, `GET /api/jobs/{id}` | סטטוס: scheduled → in_call → transcribing → processing → completed / failed |
| `POST /api/jobs/{id}/cancel` | מבטל הזמנה מתוזמנת, או מוציא את הבוט מהישיבה (מה שהוקלט עד אז מעובד) |

## פרטיות ואבטחה
- **ידיעת המשתתפים:** הבוט מופיע בישיבה בשם `BOT_NAME` וכותב בצ'אט שהישיבה מוקלטת (`BOT_ANNOUNCE_TEXT`). לפי החוק בישראל, משתתף בשיחה רשאי להקליט אותה. בכל זאת, מומלץ שתהיה מדיניות ארגונית ברורה.
- **ההקלטה:** נמחקת מהשרת אחרי עיבוד מוצלח (`KEEP_AUDIO=false`). האודיו לא נשלח לשום שירות חיצוני. ל-Claude נשלח רק טקסט התמלול.
- **הזדהות:** לאפליקציה אין כניסה משתמשים משלה. יש להציב אותה מאחורי SSO של הארגון (למשל Google IAP או oauth2-proxy). `ALLOWED_EMAIL_DOMAINS` מגביל רק את כתובת היעד של המייל.

</div>
