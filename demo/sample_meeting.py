"""Sample meeting for the demo page: dialogue, timed per word as the bot+ASR would produce,
run through the app's real transcript, e-mail and document code.

    PYTHONPATH=. python demo/sample_meeting.py demo/out
"""
import json
import sys
from pathlib import Path

from meeting_scribe.asr import Word
from meeting_scribe.align import assign_speakers
from meeting_scribe.documents import build_outputs
from meeting_scribe.mailer import render_email
from meeting_scribe.transcript import fmt_time, parse_transcript, speakers

LINES = [
    ("דנה כהן", "בוקר טוב לכולם. המטרה היום היא להחליט אם משיקים את אפליקציית הלקוחות ב-15 בינואר כמתוכנן."),
    ("יוסי לוי", "מבחינת פיתוח אנחנו כמעט שם. נשארו שני באגים במסך התשלום, ואני צריך עוד שבוע לסגור אותם."),
    ("מיכל אברהם", "הקמפיין מוכן לעלות ב-15. אם יש דחייה, אני צריכה לדעת עד יום חמישי כדי לעדכן את המדיה."),
    ("דנה כהן", "יוסי, הבאגים חוסמים השקה?"),
    ("יוסי לוי", "אחד כן, הוא משפיע על תשלום בכרטיס אשראי. השני קוסמטי ואפשר לתקן אחרי ההשקה."),
    ("דנה כהן", "אז נשאיר את התאריך, ונתקן את הבאג החוסם עד ה-8 בינואר. תעדכן אותי אם זה בסיכון."),
    ("יוסי לוי", "מקובל. אני אצטרך את נועה מה-QA ליומיים בשבוע הבא."),
    ("דנה כהן", "אני אדבר עם נועה היום ואאשר לך."),
    ("מיכל אברהם", "עוד דבר: עדיין לא החלטנו אם יש מבצע השקה של חודש חינם. זה משנה את המסרים בקמפיין."),
    ("דנה כהן", "נכון. אני מביאה את זה להנהלה ביום שני ונחזור אלייך עם תשובה."),
    ("מיכל אברהם", "בסדר. בינתיים אכין שתי גרסאות של המודעות, עם מבצע ובלי."),
    ("דנה כהן", "מצוין. נתראה שוב ביום רביעי לבדיקת מוכנות אחרונה. תודה לכולם."),
]

SUMMARY = {
    "title": "החלטת השקה – אפליקציית לקוחות",
    "executive_summary": ("הוחלט לשמור על מועד ההשקה ב-15 בינואר. באג חוסם אחד במסך התשלום בכרטיס אשראי "
                          "יתוקן עד ה-8 בינואר, והבאג הקוסמטי יתוקן אחרי ההשקה. ההחלטה על מבצע השקה של חודש "
                          "חינם תועבר להנהלה ביום שני; עד אז השיווק מכין שתי גרסאות למודעות."),
    "topics": [
        {"topic": "מוכנות הפיתוח", "summary": "שני באגים פתוחים במסך התשלום: אחד חוסם (תשלום בכרטיס אשראי), אחד קוסמטי."},
        {"topic": "קמפיין ההשקה", "summary": "הקמפיין מוכן ל-15 בינואר. נדרשת הודעה עד יום חמישי על כל דחייה."},
        {"topic": "מבצע השקה", "summary": "טרם הוחלט אם להציע חודש חינם; ההחלטה משפיעה על מסרי הקמפיין."},
    ],
    "decisions": ["מועד ההשקה נשאר 15 בינואר",
                  "הבאג החוסם בתשלום יתוקן עד 8 בינואר; הבאג הקוסמטי – אחרי ההשקה"],
    "action_items": [
        {"task": "לתקן את הבאג החוסם בתשלום בכרטיס אשראי", "owner": "יוסי לוי", "due": "8 בינואר",
         "notes": "לעדכן את דנה אם המועד בסיכון"},
        {"task": "לתאם עם נועה (QA) יומיים בשבוע הבא ולאשר ליוסי", "owner": "דנה כהן", "due": "היום", "notes": ""},
        {"task": "להביא את שאלת מבצע ההשקה להנהלה", "owner": "דנה כהן", "due": "יום שני", "notes": ""},
        {"task": "להכין שתי גרסאות למודעות – עם מבצע ובלי", "owner": "מיכל אברהם", "due": "עד החלטת ההנהלה", "notes": ""},
    ],
    "open_questions": ["האם להציע מבצע השקה של חודש חינם?"],
    "next_steps": "בדיקת מוכנות אחרונה ביום רביעי.",
}


def words_and_events():
    words, events, t = [], [], 2.0
    for name, text in LINES:
        events.append({"t": t, "speaking": [name]})
        for tok in text.split():
            dur = 0.12 + 0.045 * len(tok)
            words.append(Word(round(t, 2), round(t + dur, 2), tok))
            t += dur + 0.08
        events.append({"t": t, "speaking": []})
        t += 1.2
    return words, events


def main(out: str):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    words, events = words_and_events()
    segments = assign_speakers(words, events, lag=0)
    turns = parse_transcript(segments)
    people = speakers(turns)
    date = "2026-12-07"
    job = {"title": "ישיבת השקה שבועית", "requester_name": "דנה כהן", "requester_email": "dana@example.co.il",
           "meeting_url": "https://meet.google.com/abc-defg-hij",
           "transcription_engine": "Whisper עברית (ivrit.ai)", "summary_model": "Claude Opus 5.5"}
    link = "https://drive.google.com/drive/folders/sample"
    subject, _, body = render_email(job, SUMMARY, link, people, date, "he")
    (out / "email.html").write_text(body, encoding="utf-8")
    files = build_outputs(job=job, turns=turns, raw_transcript=segments, summary=SUMMARY,
                          participants=people, meeting_date=date, lang="he")
    for f in files:
        (out / f.name).write_bytes(f.content)
    data = {"subject": subject, "date": date, "participants": people, "files": [f.name for f in files],
            "turns": [{"speaker": t.speaker, "start": round(t.start, 1), "time": fmt_time(t.start), "text": t.text}
                      for t in turns], "summary": SUMMARY}
    (out / "demo.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(subject, len(turns), "turns", people, [f.name for f in files])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo/out")
