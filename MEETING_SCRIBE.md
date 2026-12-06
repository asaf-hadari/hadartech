<div dir="rtl">

# מתמלל ישיבות (Meeting Scribe)

מערכת ארגונית בפיתוח עצמי מלא, **בלי שירות חיצוני לבוטים או לתמלול**:
- הבוט שלנו מצטרף לישיבת **Google Meet** לפי קישור, מקליט אותה ומזהה מי מדבר.
- התמלול לעברית רץ על השרת שלנו (Whisper של ivrit.ai).
- Claude מסכם את הדיון: תקציר, נושאים, החלטות, **משימות לביצוע** (אחראי ומועד) ושאלות פתוחות.
- הקבצים נשמרים ב-Google Drive בתיקיה שהמזמין בחר.
- בסיום נשלח למזמין מייל עם הסיכום וקישור לתיקיה.

**הארגון בוחר אילו מודלים מתמללים ואילו מסכמים.** אפשר לחבר מודלים דרך ספקי הענן של הארגון עצמו (Amazon Bedrock או Gemini ב-Vertex AI). אפשר גם להשאיר את התמלול כולו על השרת, בלי שירות חיצוני.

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
מנוע תמלול לבחירה (Whisper מקומי / Amazon Transcribe / Gemini) ← מילים עם זמנים
      ▼
התאמה: כל מילה משויכת לדובר שסומן כמדבר באותו רגע (align.py)
      ▼
מודל סיכום לבחירה (Claude / Bedrock / Vertex / Gemini) ← Word / Google Docs ← Drive ← מייל
```

כל בוט רץ בתהליך נפרד. לכן קריסה של Chrome לא מפילה את השרת, ובוטים ממשיכים לרוץ גם כשהאפליקציה מופעלת מחדש.

## בחירת מודלים – לפי החלטת הארגון

מנהל המערכת קובע ב-`.env` אילו מודלים מותרים. כל רשומה בנויה כ-`ספק:מודל`, ואפשר להוסיף לפניה שם תצוגה: `שם=ספק:מודל`. הרשומה הראשונה ברשימה היא ברירת המחדל.
אם `ALLOW_REQUESTER_MODEL_CHOICE=true`, המזמין בוחר מתוך הרשימה בטופס. אחרת תמיד נעשה שימוש בברירת המחדל.
בכל מסמך סיכום מצוין באילו מודלים השתמשו.

```ini
SUMMARY_MODELS=Claude Opus 5.5=anthropic:claude-opus-5-5,Claude דרך Bedrock=bedrock:anthropic.claude-opus-5-5,Gemini=gemini:gemini-2.5-pro
TRANSCRIPTION_ENGINES=Whisper מקומי=whisper:ivrit-ai/whisper-large-v3-turbo-ct2,Amazon Transcribe=aws-transcribe:he-IL
```

### מודלי סיכום
| ספק | דוגמה | חיבור | הערות |
|---|---|---|---|
| `anthropic` | `anthropic:claude-opus-5-5` | `ANTHROPIC_API_KEY` | Claude API ישירות |
| `bedrock` | `bedrock:anthropic.claude-opus-5-5` | הרשאות AWS ו-`AWS_REGION` | Claude דרך **Amazon Bedrock** בחשבון ה-AWS של הארגון |
| `bedrock` | `bedrock:amazon.nova-pro-v1:0` (או Llama, Mistral וכו') | כנ"ל | **כל מודל אחר ב-Bedrock** דרך Converse API |
| `vertex-claude` | `vertex-claude:claude-opus-5-5` | `GOOGLE_CLOUD_PROJECT` | Claude דרך Google Vertex AI |
| `gemini` | `gemini:gemini-2.5-pro` | `GOOGLE_CLOUD_PROJECT` (**Vertex AI ארגוני**) או `GEMINI_API_KEY` | Gemini. מומלץ להשתמש בדגם העדכני שזמין בפרויקט |

במודלי Claude, אם בקשת סיכום נדחית על ידי מסנני הבטיחות, המערכת מנסה שוב על מודל הגיבוי שמוגדר ב-`CLAUDE_REFUSAL_FALLBACK_MODEL`. זה עובד בכל שלושת הערוצים (ישיר, Bedrock ו-Vertex).

### מנועי תמלול
| ספק | דוגמה | איפה האודיו מעובד | הערות |
|---|---|---|---|
| `whisper` | `whisper:ivrit-ai/whisper-large-v3-turbo-ct2` | **על השרת שלנו בלבד** | מודל עברית של ivrit.ai. מומלץ GPU |
| `aws-transcribe` | `aws-transcribe:he-IL` | Amazon Transcribe בחשבון ה-AWS של הארגון | נדרש `AWS_TRANSCRIBE_BUCKET`. האודיו והתוצאה נמחקים מ-S3 בסיום |
| `gemini` | `gemini:gemini-2.5-pro` | Gemini (Vertex AI / API) | האודיו נשלח במקטעים של 10 דקות. הזמנים מדויקים פחות, ולכן השיוך לדוברים פחות מדויק |

### הגדרת החיבורים
- **Amazon Bedrock / Transcribe**
  - הרשאות AWS רגילות: IAM Role של השרת, `AWS_PROFILE`, או `AWS_ACCESS_KEY_ID` עם `AWS_SECRET_ACCESS_KEY`.
  - הרשאות IAM נדרשות: `bedrock:InvokeModel*`, `bedrock:Converse*`, `transcribe:*TranscriptionJob` ו-`s3:PutObject/GetObject/DeleteObject` על ה-bucket.
  - ב-Bedrock צריך להפעיל גישה למודלים הרצויים (Model access).
- **Vertex AI (Gemini ארגוני או Claude)**
  - `GOOGLE_CLOUD_PROJECT` ו-`GOOGLE_CLOUD_LOCATION`.
  - ההזדהות נעשית עם אותו חשבון שירות (`GOOGLE_SERVICE_ACCOUNT_FILE`), שצריך לקבל את התפקיד `Vertex AI User`.
  - ל-Claude ב-Vertex צריך להפעיל את המודל ב-Model Garden.
- **שמירת המידע בתוך הארגון:** עם Bedrock או Vertex AI, התמלול והסיכום עוברים רק דרך חשבון הענן של הארגון. עם Whisper, האודיו לא יוצא מהשרת בכלל.

## כמה מזמינים, כמה ישיבות

- **כמה אנשים מזמינים את אותה ישיבה:** נכנס **בוט אחד** ונוצר **סיכום אחד**.
  - **מתי שתי הזמנות נחשבות לאותה ישיבה:** כשהן לאותו קישור Meet, בהפרש של עד 3 שעות. קישורים של ישיבות קבועות חוזרים כל שבוע, אבל כל מועד נחשב ישיבה נפרדת.
  - **שמירה ושליחה:** כל מזמין מקבל מייל משלו. הקבצים נשמרים בכל תיקייה שנבחרה, וכל תיקייה משותפת עם מי שבחר בה.
  - **מועד ההצטרפות:** הבוט נכנס במועד המוקדם ביותר שמישהו ביקש.
  - **מודלים:** נעשה שימוש במודלים שנבחרו בהזמנה הראשונה.
  - **ביטול:** כשמזמין מבטל, רק הוא מוסר מרשימת המקבלים. הבוט מתבטל רק כשאחרון המזמינים מבטל.
- **כמה ישיבות שונות באותה שעה:** כל ישיבה מקבלת בוט נפרד, עד `MAX_CONCURRENT_BOTS`.
  - מעבר למגבלה, הבוט הבא ממתין עד שבוט אחר מסיים, כלומר נכנס באיחור. הטופס מתריע על כך כבר בזמן ההזמנה.
  - כדאי לקבוע את המגבלה לפי מספר הישיבות המקבילות בשעת השיא: כליבה אחת ו-1GB זיכרון לכל בוט.
- **חשבון בוט אחד בכמה ישיבות במקביל:** כל בוט רץ בדפדפן נפרד עם עותק של אותו פרופיל. כדאי לוודא בפיילוט ש-Google לא מנתקת חיבורים מקבילים של אותו חשבון. אם כן, אפשר להשתמש בכמה חשבונות בוט.

## דרישות שרת
| רכיב | הערה |
|---|---|
| Linux עם Xvfb, PulseAudio, ffmpeg ו-Chrome/Chromium | נכלל ב-Dockerfile |
| כל בוט פעיל | כ-1 ליבת CPU ו-1GB זיכרון (`MAX_CONCURRENT_BOTS`) |
| תמלול ב-Whisper מקומי | **מומלץ מאוד GPU** (NVIDIA, 8GB ומעלה): שעת ישיבה מתומללת בכמה דקות. ב-CPU זה לוקח בערך כאורך הישיבה ויותר |
| המודל `ivrit-ai/whisper-large-v3-turbo-ct2` | יורד מ-Hugging Face בהפעלה הראשונה (כ-1.6GB) ונשמר ב-`/data/models` |

## אפליקציה בטלפון וכניסה עם Google של הארגון

**מה העובדים מקבלים:** אפליקציה שמותקנת במסך הבית של הטלפון (PWA), באנדרואיד ובאייפון, בלי חנות אפליקציות.
- הכניסה היא עם חשבון Google של הארגון, ורק עובדי הארגון יכולים להתחבר.
- המייל של המזמין נקבע לפי המשתמש המחובר, וכל עובד רואה רק את ההזמנות שלו.
- **באנדרואיד** אפשר לשתף קישור Meet מתוך היומן או מ-Gmail ישירות לאפליקציה ("שיתוף" ← "מתמלל"), והקישור ממולא בטופס.

> הבוט עצמו רץ על **שרת**, לא בטלפון. הטלפון משמש להזמנה ולמעקב.

### 1. שרת (מומלץ: Google Cloud של הארגון)
1. ב-Google Cloud Console יוצרים מכונה וירטואלית (Compute Engine) עם Ubuntu 24.04:
   - `e2-standard-4` (4 ליבות, 16GB) מתאים לעד שלושה בוטים במקביל.
   - לתמלול Whisper מהיר צריך מכונה עם GPU, למשל `g2-standard-8` עם NVIDIA L4. בלי GPU אפשר לבחור Bedrock או Gemini לתמלול.
2. מקצים כתובת IP קבועה ופותחים את פורטים 80 ו-443.
3. ב-DNS של הארגון יוצרים רשומה, למשל `scribe.example.co.il`, שמצביעה לכתובת ה-IP.
4. על השרת:
   ```bash
   sudo apt install -y docker.io docker-compose-v2 git
   git clone <repo> && cd hadartech
   cp .env.example .env && nano .env      # DOMAIN, PUBLIC_BASE_URL והשאר
   mkdir secrets && cp ~/service-account.json secrets/
   sudo docker compose up -d --build
   ```
   Caddy מנפיק תעודת HTTPS אוטומטית. HTTPS נדרש גם להתקנה בטלפון וגם לכניסה עם Google.

### 2. כניסה עם Google (OAuth) – בפרויקט ה-Google Cloud של הארגון
1. **APIs & Services → OAuth consent screen:**
   - User type: **Internal**. כך רק משתמשי ה-Workspace של הארגון יכולים להתחבר, ואין צורך באישור של Google.
   - שם האפליקציה: "מתמלל ישיבות".
2. **APIs & Services → Credentials → Create credentials → OAuth client ID:**
   - סוג: **Web application**.
   - Authorized redirect URI: `https://scribe.example.co.il/auth/callback`.
3. מעתיקים את ה-Client ID וה-Client Secret ל-`.env`:
   - `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`.
   - `SESSION_SECRET`: מחרוזת אקראית ארוכה.
   - `ALLOWED_EMAIL_DOMAINS`: הדומיין של הארגון.
4. מפעילים מחדש: `sudo docker compose up -d`.

### 3. התקנה בטלפון
- **אנדרואיד (Chrome):**
  1. נכנסים ל-`https://scribe.example.co.il` ומתחברים עם חשבון הארגון.
  2. תפריט ⋮ ← **"התקנת אפליקציה"** (או "הוספה למסך הבית").
- **אייפון (Safari):**
  1. נכנסים לכתובת ומתחברים.
  2. כפתור השיתוף ← **"הוספה למסך הבית"**.
  
  הדף מציג את ההסבר הזה אוטומטית באייפון.

#### אייפון: שליחת קישור מהיומן לאפליקציה (קיצור דרך)
באייפון אפליקציית אתר לא יכולה להופיע בתפריט השיתוף. קיצור דרך פותר את זה, ומגדירים אותו פעם אחת:
1. פותחים את אפליקציית **קיצורים (Shortcuts)** ← **+** ← נותנים שם: "מתמלל ישיבות".
2. לוחצים על ⓘ ומפעילים **"הצג בגיליון השיתוף"** (Show in Share Sheet). סוגי קלט: כתובות URL וטקסט.
3. מוסיפים פעולה **"קידוד URL"** (URL Encode) על **קלט קיצור הדרך** (Shortcut Input).
4. מוסיפים פעולה **"פתח כתובות URL"** (Open URLs) עם הכתובת:
   `https://scribe.example.co.il/?meeting=` ואחריה **"טקסט מקודד"** (Encoded Text).

**השימוש:** בהזמנה ביומן או במייל לוחצים על הקישור לחיצה ארוכה (או על "שיתוף"), ובוחרים **"מתמלל ישיבות"**. האפליקציה נפתחת עם הקישור כבר בטופס.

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

## בדיקה בדפדפן בלי התקנה (Google Colab)
הקובץ `colab/meeting_trial.ipynb` מתמלל ומסכם הקלטה ישירות בדפדפן:
1. נכנסים ל-[colab.research.google.com](https://colab.research.google.com) ← **קובץ ← העלאת מחברת** (File ← Upload notebook) ← בוחרים את הקובץ.
2. מריצים את התאים לפי הסדר ומדביקים מפתח Gemini כשמתבקשים.

ההוראות המלאות כתובות בתוך המחברת.

## בדיקה מהירה עם Gemini חינמי – מקובץ הקלטה

הדרך הקצרה לבדוק את איכות התמלול והסיכום בעברית. לא צריך בוט, Drive, מייל או שרת: מספיק מחשב ומפתח Gemini.

1. **מפתח Gemini:** נכנסים ל-[aistudio.google.com](https://aistudio.google.com) עם חשבון Gmail ← **Get API key** ← **Create API key**. המפתח חינמי ולא צריך כרטיס אשראי.
   > מינוי Gemini באפליקציה (Google One AI) **לא** כולל גישת API. צריך את המפתח מ-AI Studio.
2. **התקנה במחשב:** צריך Python 3.11 ומעלה ו-[ffmpeg](https://ffmpeg.org/download.html). בתיקיית הפרויקט מריצים:
   ```bash
   pip install -r requirements.txt
   ```
3. **קובץ `.env`** בתיקיית הפרויקט:
   ```
   GEMINI_API_KEY=המפתח-שלך
   TRANSCRIPTION_ENGINES=gemini:gemini-2.5-flash
   SUMMARY_MODELS=gemini:gemini-2.5-flash
   ```
4. **הרצה על הקלטה** של ישיבת ניסיון. אפשר כל קובץ אודיו או וידאו, למשל הקלטה מהטלפון (m4a) או הקלטת Meet (mp4):
   ```bash
   python -m meeting_scribe.try_file meeting.m4a --title "ישיבת בדיקה"
   ```
   תוך כמה דקות נוצרת תיקייה `results` ובה:
   - קובץ Word של הסיכום, כולל משימות לביצוע;
   - קובץ Word של התמלול לפי דוברים;
   - קובץ טקסט.

   את מודל הסיכום אפשר להחליף להשוואה, למשל `--model gemini:gemini-2.5-pro`.

**הדוברים בבדיקה מקובץ:** אין כאן בוט שרואה בישיבה מי מדבר. Gemini מבחין בין הקולות בעצמו ומסמן "דובר 1", "דובר 2", או שם, כשמישהו מציג את עצמו או פונים אליו בשמו. בישיבה אמיתית, הבוט מצמיד לכל דובר את שמו כפי שהוא מופיע ב-Meet.

> ⚠️ **פרטיות:** בשכבה החינמית של Gemini, Google רשאית להשתמש בתוכן לשיפור המודלים. לבדיקה משתמשים בהקלטת ניסיון. בשימוש בארגון עוברים ל-Gemini בתשלום או ל-Vertex AI, שבהם התוכן לא משמש לאימון.
>
> שמות המודלים משתנים מדי פעם. את הרשימה העדכנית רואים ב-AI Studio.

## בדיקה עם חשבון Google חינמי (לפני חיבור הארגון)

אפשר לבדוק את כל התהליך עם חשבון Gmail פרטי. ההבדל מהגדרת הארגון: בחשבון חינמי אין חשבון שירות עם הרשאות לכל הארגון (Workspace). במקומו, החשבון מאשר פעם אחת לאפליקציה לשמור קבצים ב-Drive שלו ולשלוח מיילים ממנו.

**מה צריך:**
- **החשבון שלך** (`you@gmail.com`) – מזמין את התמלול; הקבצים נשמרים ב-Drive שלו והמיילים נשלחים ממנו.
- **חשבון Gmail נוסף לבוט** (למשל `scribe.bot.test@gmail.com`) – הבוט נכנס לישיבה בשמו. לא כדאי להשתמש בחשבון שלך, כי אז הבוט ייראה בישיבה כמוך.

### 1. פרויקט Google Cloud (חינם)
1. נכנסים ל-[console.cloud.google.com](https://console.cloud.google.com) עם החשבון שלך ויוצרים פרויקט.
2. **APIs & Services ← Library** – מפעילים את **Google Drive API** ואת **Gmail API**.
3. **OAuth consent screen**:
   - User type: **External**. מצב **Testing** מספיק.
   - ב-**Test users** מוסיפים את `you@gmail.com`.
4. **Credentials ← Create credentials ← OAuth client ID ← Web application**, ומוסיפים ב-Authorized redirect URIs:
   - `https://<הכתובת שלך>/auth/callback` (כניסה לאפליקציה)
   - `http://localhost:8765/` (החיבור החד-פעמי ל-Drive ול-Gmail)

### 2. הגדרות ב-`.env`
```
ALLOWED_EMAIL_DOMAINS=
ALLOWED_EMAILS=you@gmail.com
GOOGLE_OAUTH_CLIENT_ID=...
GOOGLE_OAUTH_CLIENT_SECRET=...
STORAGE_BACKEND=gdrive
GOOGLE_SERVICE_ACCOUNT_FILE=
GOOGLE_USER_TOKEN_FILE=/secrets/google-user-token.json
MAIL_BACKEND=gmail
MAIL_FROM=you@gmail.com
```
`ALLOWED_EMAILS` מגביל את הכניסה לכתובות שברשימה בלבד, כך שאף אחד אחר לא יכול להשתמש בשרת הבדיקה.

### 3. חיבור Drive ו-Gmail (פעם אחת)
```bash
python -m meeting_scribe.google_connect --out secrets/google-user-token.json
```
1. פותחים את הקישור שמודפס ומתחברים עם `you@gmail.com`.
2. Google מציג אזהרה "האפליקציה לא אומתה", כי היא במצב בדיקה. לוחצים **Continue** ומסמנים את שתי ההרשאות.
3. הקובץ נשמר. אם הפקודה רצה על שרת בלי דפדפן, פותחים את הקישור במחשב. הדפדפן יסיים בדף localhost שלא נטען, ומדביקים את הכתובת מהשורה שלו בחלון הפקודה.

> ⚠️ במצב Testing, Google מבטל את האישור אחרי **7 ימים**, ואז צריך להריץ את הפקודה שוב. זה בסדר לבדיקה. לשימוש קבוע עוברים להגדרת Workspace שבסעיף הבא.

### 4. חשבון הבוט
מריצים `python -m meeting_scribe.bot.login` ומתחברים עם חשבון הבוט (ראו "הגדרת חשבון הבוט" למעלה). בישיבה של חשבון פרטי, הבוט ממתין בלובי עד שמארח הישיבה לוחץ **"קבלה" (Admit)**.

### 5. תמלול וסיכום בלי שרת חזק
מחשב רגיל בלי כרטיס מסך מתמלל לאט מאוד. לבדיקה אפשר להשתמש ב-Gemini עם מפתח API מ-[aistudio.google.com](https://aistudio.google.com):
```
GEMINI_API_KEY=...
TRANSCRIPTION_ENGINES=gemini:gemini-2.5-flash
SUMMARY_MODELS=gemini:gemini-2.5-flash
```
אפשר גם להשאיר את Claude לסיכום עם `ANTHROPIC_API_KEY`.

> ⚠️ בשכבה החינמית של Gemini, Google רשאית להשתמש בתוכן לשיפור המודלים. לבדיקה משתמשים בישיבת ניסיון, לא בישיבה אמיתית של הארגון.

### 6. איפה מריצים
- **במחשב שלך:** `docker compose run --rm -p 8000:8000 app` ופותחים `http://localhost:8000` (ב-`PUBLIC_BASE_URL=http://localhost:8000`, ובכתובות ההפניה של ה-OAuth Client מוסיפים `http://localhost:8000/auth/callback`). כך בודקים את התהליך מהמחשב.
- **עם הטלפון:** צריך כתובת HTTPS. מקימים מכונה בענן לפי הסעיף "שרת" למעלה. חשבון Google Cloud חדש מקבל קרדיט ניסיון.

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

## התקנה במחשב שלך (Mac / Windows) – לבדיקה

הבוט צריך מסך וירטואלי ורמקולים וירטואליים, שקיימים רק ב-Linux. לכן במק ובווינדוס האפליקציה רצה בתוך **Docker**, שמריץ עבורה סביבת Linux קטנה. לא צריך דומיין או שרת.

**מה צריך:**
- מחשב עם 8GB זיכרון לפחות.
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (חינם לשימוש אישי ולעסקים קטנים). מתקינים, פותחים, ומחכים שהלוויתן בשורת המשימות יפסיק להבהב.
- מפתח Gemini חינמי מ-[aistudio.google.com](https://aistudio.google.com) ← **Get API key**.

**שלבים:**
1. **מורידים את הקוד:** ב-GitHub פותחים את המאגר ואת ה-branch עם האפליקציה ← **Code** ← **Download ZIP**, ופורסים לתיקייה. או עם git:
   ```bash
   git clone -b claude/charming-ride-4ijk1x https://github.com/asaf-hadari/hadartech.git
   cd hadartech
   ```
2. **קובץ הגדרות:** מעתיקים את `.env.local.example` לקובץ חדש בשם `.env.local`, ומדביקים את מפתח Gemini אחרי `GEMINI_API_KEY=`.
3. **הפעלה:** פותחים Terminal (במק) או PowerShell (בווינדוס) בתיקיית הפרויקט ומריצים:
   ```bash
   docker compose -f docker-compose.local.yml up --build
   ```
   בפעם הראשונה ההכנה לוקחת 5–15 דקות. בסוף מופיעה השורה `Uvicorn running on http://0.0.0.0:8000`.
4. **שימוש:** פותחים בדפדפן `http://localhost:8000`, מדביקים קישור Meet, כותבים מייל ותיקייה (למשל `בדיקות`) ושולחים.
5. **בישיבה:** הבוט מבקש להצטרף בשם "מתמלל ישיבות", ומארח הישיבה לוחץ **"קבלה" (Admit)**. כשכל המשתתפים עוזבים, הבוט יוצא ומתחיל לעבד.
6. **התוצאה:**
   - הקבצים מופיעים בתיקייה `data/transcripts/<התיקייה שבחרת>` בתוך תיקיית הפרויקט.
   - המייל מודפס בחלון ה-Terminal. לשליחת מייל אמיתי, ראו את ההערות על "סיסמת אפליקציה" של Gmail בקובץ `.env.local`.

**עצירה:** `Ctrl+C` בחלון, או `docker compose -f docker-compose.local.yml down`.

**בבדיקה מהמחשב:**
- הבוט נכנס כאורח, בלי חשבון Google. כך מתאים לבדיקה. בארגון הבוט מקבל חשבון משלו (ראו "הגדרת חשבון הבוט").
- התמלול נעשה ב-Gemini, כי Whisper על מחשב בלי כרטיס מסך איטי מאוד.
- כדי להשתמש מהטלפון ולקבל קבצים ב-Drive צריך שרת עם כתובת HTTPS. ראו "אפליקציה בטלפון".
- אם המחשב נכנס למצב שינה, הבוט נעצר. השאירו אותו ער במהלך הישיבה.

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
| `GET /api/options` | המודלים שמותר לבחור |
| `POST /api/jobs` | `{meeting_url, requester_email, folder, title?, requester_name?, join_at?, transcription_engine?, summary_model?}` |
| `GET /api/jobs`, `GET /api/jobs/{id}` | סטטוס: scheduled → in_call → transcribing → processing → completed / failed |
| `POST /api/jobs/{id}/cancel` | `{email?}`: כשיש כמה מזמינים, מסיר רק את המזמין הזה. אחרת מבטל הזמנה מתוזמנת או מוציא את הבוט מהישיבה (מה שהוקלט עד אז מעובד) |

## פרטיות ואבטחה
- **ידיעת המשתתפים:** הבוט מופיע בישיבה בשם `BOT_NAME` וכותב בצ'אט שהישיבה מוקלטת (`BOT_ANNOUNCE_TEXT`). לפי החוק בישראל, משתתף בשיחה רשאי להקליט אותה. בכל זאת, מומלץ שתהיה מדיניות ארגונית ברורה.
- **ההקלטה:** נמחקת מהשרת אחרי עיבוד מוצלח (`KEEP_AUDIO=false`).
  - עם Whisper מקומי האודיו לא יוצא מהשרת.
  - עם Amazon Transcribe או Gemini, האודיו נשלח לחשבון הענן של הארגון.
  - למודל הסיכום נשלח רק טקסט התמלול.
- **הזדהות:** כניסה עם Google של הארגון (`GOOGLE_OAUTH_CLIENT_ID`). בלי ההגדרה הזו אין כניסה בכלל, ואז אסור לחשוף את האפליקציה לאינטרנט. זה מתאים רק לפיתוח.

</div>
