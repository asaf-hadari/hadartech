# Builds meeting_trial.ipynb from notebook_logic.py:  python colab/build_notebook.py colab/meeting_trial.ipynb
import json, sys
import os
logic = open(os.path.join(os.path.dirname(__file__), "notebook_logic.py"), encoding="utf-8").read()

def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": f'<div dir="rtl">\n\n{text.strip()}\n\n</div>'}
def code(src, title=None):
    meta = {"cellView": "form"} if title else {}
    return {"cell_type": "code", "metadata": meta, "execution_count": None, "outputs": [], "source": src.strip()}

cells = [
md("""
# בדיקת תמלול וסיכום ישיבות בעברית

המחברת הזו מתמללת הקלטה של ישיבה לפי דוברים ומסכמת אותה עם משימות לביצוע, ישירות בדפדפן, בלי להתקין כלום. זו אותה דרך עבודה של אפליקציית "מתמלל ישיבות".

**מה צריך:**
1. מפתח Gemini חינמי: נכנסים ל-[aistudio.google.com](https://aistudio.google.com) ← **Get API key** ← **Create API key**, ומעתיקים.
2. הקלטה של ישיבה: קובץ אודיו או וידאו (m4a, mp3, wav, mp4…).

**איך מריצים:** לוחצים על ▶ בכל תא לפי הסדר, מלמעלה למטה. או בתפריט: **סביבת זמן ריצה ← הפעלת הכול** (Runtime ← Run all).

> ⚠️ **פרטיות:** בשכבה החינמית של Gemini, Google רשאית להשתמש בתוכן לשיפור המודלים. לבדיקה השתמשו בהקלטת ניסיון, לא בישיבה רגישה של הארגון.
"""),
md("## שלב 1: התקנת הרכיבים (כחצי דקה)"),
code("""
# @title התקנה
!pip -q install google-genai python-docx
print("מוכן ✓")
""", True),
md("""
## שלב 2: מפתח והגדרות
- `MEETING_TITLE`: נושא הישיבה.
- `TRANSCRIBE_MODEL`: המודל שמתמלל.
- `SUMMARY_MODEL`: המודל שמסכם.

התא יבקש להדביק את המפתח. אפשר גם לשמור אותו פעם אחת ב-🔑 **Secrets** (בסרגל הימני או השמאלי של Colab) בשם `GEMINI_API_KEY`, ואז לא צריך להדביק בכל פעם.
"""),
code("""
# @title מפתח והגדרות
MEETING_TITLE = "ישיבת בדיקה"  # @param {type:"string"}
TRANSCRIBE_MODEL = "gemini-2.5-flash"  # @param ["gemini-2.5-flash", "gemini-2.5-pro"] {allow-input: true}
SUMMARY_MODEL = "gemini-2.5-pro"  # @param ["gemini-2.5-pro", "gemini-2.5-flash"] {allow-input: true}

from getpass import getpass
from google import genai

try:
    from google.colab import userdata
    API_KEY = userdata.get("GEMINI_API_KEY")
except Exception:
    API_KEY = None
if not API_KEY:
    API_KEY = getpass("הדביקו את מפתח Gemini ולחצו Enter: ").strip()
client = genai.Client(api_key=API_KEY)
print("המפתח נקלט ✓")
""", True),
md("## שלב 3: קוד התמלול והסיכום\nאין צורך לשנות כאן כלום, רק להריץ."),
code("# @title קוד (להריץ בלבד)\n" + logic, True),
md("## שלב 4: העלאת ההקלטה\nאחרי ההרצה מופיע כפתור **Choose Files**. בוחרים את קובץ ההקלטה."),
code("""
# @title העלאת קובץ
from google.colab import files
uploaded = files.upload()
AUDIO = next(iter(uploaded))
print("הועלה:", AUDIO)
""", True),
md("## שלב 5: תמלול וסיכום\nלוקח בערך דקה עד שלוש לכל 10 דקות הקלטה. בסוף הסיכום מוצג כאן, וקובצי ה-Word יורדים למחשב בקובץ ZIP אחד."),
code("""
# @title הרצה
import shutil
from IPython.display import HTML, display

summary, turns, people, out_files = run(client, AUDIO, MEETING_TITLE, TRANSCRIBE_MODEL, SUMMARY_MODEL)
display(HTML(html_report(summary, turns, people)))
zip_path = shutil.make_archive("תוצאות_תמלול", "zip", "תוצאות")
files.download(zip_path)
""", True),
md("""
## אם משהו לא עובד
- **"API key not valid":** המפתח לא הודבק נכון. מריצים שוב את שלב 2.
- **"model not found":** שם המודל השתנה. בשלב 2 בוחרים מודל אחר או מקלידים שם מהרשימה ב-AI Studio.
- **הודעה על מגבלת שימוש:** המחברת ממתינה ומנסה שוב לבד. בהקלטה ארוכה מאוד זה יכול לקחת זמן.
- **הקבצים לא ירדו:** הם נמצאים בתיקייה **תוצאות** בסרגל הקבצים 📁 של Colab, ואפשר להוריד אותם משם.
"""),
]
nb = {"nbformat": 4, "nbformat_minor": 0,
      "metadata": {"colab": {"provenance": [], "name": "בדיקת תמלול ישיבות"},
                   "kernelspec": {"name": "python3", "display_name": "Python 3"}, "language_info": {"name": "python"}},
      "cells": cells}
json.dump(nb, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("written", sys.argv[1])
