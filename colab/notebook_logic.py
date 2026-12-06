import datetime as dt
import html
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from google.genai import types

CHUNK_SECONDS = 600  # 10 דקות לכל בקשה

SEGMENTS_SCHEMA = {
    "type": "object",
    "properties": {"segments": {"type": "array", "items": {
        "type": "object",
        "properties": {"start": {"type": "number"}, "end": {"type": "number"},
                       "speaker": {"type": "string"}, "text": {"type": "string"}},
        "required": ["start", "end", "speaker", "text"]}}},
    "required": ["segments"],
}

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "executive_summary": {"type": "string"},
        "topics": {"type": "array", "items": {"type": "object", "properties": {
            "topic": {"type": "string"}, "summary": {"type": "string"}}, "required": ["topic", "summary"]}},
        "decisions": {"type": "array", "items": {"type": "string"}},
        "action_items": {"type": "array", "items": {"type": "object", "properties": {
            "task": {"type": "string"}, "owner": {"type": "string"}, "due": {"type": "string"},
            "notes": {"type": "string"}}, "required": ["task", "owner", "due", "notes"]}},
        "open_questions": {"type": "array", "items": {"type": "string"}},
        "next_steps": {"type": "string"},
    },
    "required": ["title", "executive_summary", "topics", "decisions", "action_items", "open_questions",
                 "next_steps"],
}

SUMMARY_SYSTEM = """You write minutes for an organization's online meetings from a speaker-labeled transcript.
Write everything in Hebrew. Be faithful to the transcript: do not invent decisions, owners or dates.
- Decisions: only things the participants actually agreed on.
- Action items: concrete tasks someone committed to or was asked to do. Use the speaker's name as
  the owner when it is clear; leave owner/due empty when the meeting did not specify them.
- Open questions: issues raised but left unresolved.
Automatic transcription may contain errors; infer the intended meaning where it is obvious,
and do not quote garbled text."""


def _call(client, **kw):
    """בקשה ל-Gemini, עם המתנה וניסיון חוזר כשמגיעים למגבלת השימוש החינמית."""
    for attempt in range(6):
        try:
            return client.models.generate_content(**kw)
        except Exception as e:  # noqa: BLE001
            if attempt < 5 and ("429" in str(e) or "RESOURCE_EXHAUSTED" in str(e) or "503" in str(e)):
                print(f"   מגבלת שימוש זמנית – ממתין {30 * (attempt + 1)} שניות…")
                time.sleep(30 * (attempt + 1))
                continue
            raise


def _chunks(audio_path, tmp):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(audio_path), "-vn", "-f", "segment",
                    "-segment_time", str(CHUNK_SECONDS), "-ac", "1", "-ar", "16000", "-c:a", "flac",
                    str(Path(tmp) / "chunk%04d.flac")], check=True)
    return sorted(Path(tmp).glob("chunk*.flac"))


def _hebrew_label(label):
    m = re.fullmatch(r"(?:speaker|דובר)\s*(\d+)", (label or "").strip(), re.I)
    return f"דובר {m.group(1)}" if m else ((label or "").strip() or "דובר לא מזוהה")


def transcribe(client, model, audio_path):
    segments = []
    with tempfile.TemporaryDirectory() as tmp:
        chunks = _chunks(audio_path, tmp)
        for i, chunk in enumerate(chunks):
            print(f"   מתמלל חלק {i + 1} מתוך {len(chunks)}…")
            known = sorted({s["speaker"] for s in segments})
            prompt = ("Transcribe this meeting audio verbatim in Hebrew (keep English terms as spoken). "
                      "Split into short segments at pauses or speaker changes. For each segment give start and end "
                      "in seconds from the beginning of THIS audio clip. Do not translate or summarize. "
                      "Label each segment's voice as speaker: \"דובר 1\", \"דובר 2\"… in order of first appearance, "
                      "or by name when a speaker clearly introduces themselves or is addressed by name.")
            if known:
                prompt += (" This clip continues a longer meeting; speakers identified so far: " + ", ".join(known)
                           + ". Reuse those labels for the same voices.")
            resp = _call(client, model=model,
                         contents=[types.Part.from_bytes(data=chunk.read_bytes(), mime_type="audio/flac"), prompt],
                         config=types.GenerateContentConfig(response_mime_type="application/json",
                                                            response_json_schema=SEGMENTS_SCHEMA))
            offset = i * CHUNK_SECONDS
            for s in json.loads(resp.text)["segments"]:
                text = s["text"].strip()
                if text:
                    segments.append({"start": offset + float(s["start"]), "end": offset + float(s["end"]),
                                     "speaker": _hebrew_label(s.get("speaker")), "text": text})
    # מיזוג קטעים רצופים של אותו דובר
    turns = []
    for s in segments:
        if turns and turns[-1]["speaker"] == s["speaker"] and s["start"] - turns[-1]["end"] <= 2.0:
            turns[-1]["text"] += " " + s["text"]
            turns[-1]["end"] = s["end"]
        else:
            turns.append(dict(s))
    return turns


def fmt_time(seconds):
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def transcript_text(turns):
    return "\n\n".join(f"[{fmt_time(t['start'])}] {t['speaker']}: {t['text']}" for t in turns)


def summarize(client, model, turns, title, date):
    people = list(dict.fromkeys(t["speaker"] for t in turns))
    user = (f"Meeting: {title or '(untitled)'}\nDate: {date}\nParticipants: {', '.join(people)}\n\n"
            f"<transcript>\n{transcript_text(turns)}\n</transcript>")
    resp = _call(client, model=model, contents=user,
                 config=types.GenerateContentConfig(system_instruction=SUMMARY_SYSTEM,
                                                    response_mime_type="application/json",
                                                    response_json_schema=SUMMARY_SCHEMA))
    return json.loads(resp.text), people


# ---------- מסמכי Word מימין לשמאל ----------
def _new_doc():
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(11)
    style.element.rPr.rFonts.set(qn("w:cs"), "Arial")  # גופן לעברית
    return doc


def _save_rtl(doc, path):
    """כל פסקה ומילה מימין לשמאל, והטבלאות מימין לשמאל."""
    paras = doc.paragraphs + [p for t in doc.tables for row in t.rows for c in row.cells for p in c.paragraphs]
    for p in paras:
        ppr = p._p.get_or_add_pPr()
        if ppr.find(qn("w:bidi")) is None:
            ppr.append(OxmlElement("w:bidi"))
        for r in p.runs:
            rpr = r._r.get_or_add_rPr()
            if rpr.find(qn("w:rtl")) is None:
                rpr.append(OxmlElement("w:rtl"))
    for t in doc.tables:
        if t._tbl.tblPr.find(qn("w:bidiVisual")) is None:
            t._tbl.tblPr.append(OxmlElement("w:bidiVisual"))
    doc.save(path)


def _p(doc, text, style=None):
    return doc.add_paragraph(text, style=style) if style else doc.add_paragraph(text)


def _h(doc, text, level):
    return doc.add_heading(text, level)


def summary_docx(summary, people, date, path):
    doc = _new_doc()
    _h(doc, f"סיכום ישיבה: {summary.get('title', '')}", 0)
    _p(doc, f"תאריך: {date}")
    _p(doc, f"משתתפים: {', '.join(people)}")
    _h(doc, "תקציר", 1)
    _p(doc, summary.get("executive_summary", ""))
    if summary.get("topics"):
        _h(doc, "נושאים שנדונו", 1)
        for t in summary["topics"]:
            _h(doc, t["topic"], 2)
            _p(doc, t["summary"])
    _h(doc, "החלטות", 1)
    for d in summary.get("decisions") or ["אין"]:
        _p(doc, d, "List Bullet")
    _h(doc, "משימות לביצוע", 1)
    items = summary.get("action_items") or []
    if items:
        table = doc.add_table(rows=1, cols=5)
        table.style = "Table Grid"
        table.autofit = False
        widths = [Cm(1), Cm(6.8), Cm(2.8), Cm(2.4), Cm(3)]
        for cell, h in zip(table.rows[0].cells, ["#", "משימה", "אחראי", "מועד", "הערות"]):
            cell.text = h
        for i, a in enumerate(items, 1):
            for cell, v in zip(table.add_row().cells, [str(i), a["task"], a["owner"], a["due"], a["notes"]]):
                cell.text = v
        for col, w in zip(table.columns, widths):
            col.width = w
            for cell in col.cells:
                cell.width = w
    else:
        _p(doc, "אין")
    if summary.get("open_questions"):
        _h(doc, "שאלות פתוחות", 1)
        for q in summary["open_questions"]:
            _p(doc, q, "List Bullet")
    if summary.get("next_steps"):
        _h(doc, "צעדים הבאים", 1)
        _p(doc, summary["next_steps"])
    _save_rtl(doc, path)


def transcript_docx(turns, title, people, date, path):
    doc = _new_doc()
    _h(doc, f"תמלול ישיבה: {title}", 0)
    _p(doc, f"תאריך: {date}")
    _p(doc, f"משתתפים: {', '.join(people)}")
    for t in turns:
        _p(doc, f"[{fmt_time(t['start'])}] {t['speaker']}: {t['text']}")
    _save_rtl(doc, path)


def html_report(summary, turns, people):
    e = html.escape
    rows = "".join(f"<tr><td>{i}</td><td>{e(a['task'])}</td><td>{e(a['owner'])}</td><td>{e(a['due'])}</td></tr>"
                   for i, a in enumerate(summary.get("action_items") or [], 1))
    tr = "".join(f"<p><span style='color:#888'>{fmt_time(t['start'])}</span> <b>{e(t['speaker'])}:</b> {e(t['text'])}</p>"
                 for t in turns)
    lst = lambda xs: "".join(f"<li>{e(x)}</li>" for x in xs) or "<li>אין</li>"  # noqa: E731
    return f"""<div dir="rtl" style="font-family:Arial,sans-serif;font-size:15px;line-height:1.6;max-width:900px">
<h2>{e(summary.get('title', ''))}</h2>
<p><b>משתתפים:</b> {e(', '.join(people))}</p>
<h3>תקציר</h3><p>{e(summary.get('executive_summary', ''))}</p>
<h3>החלטות</h3><ul>{lst(summary.get('decisions') or [])}</ul>
<h3>משימות לביצוע</h3>
<table border="1" cellpadding="6" style="border-collapse:collapse"><tr><th>#</th><th>משימה</th><th>אחראי</th><th>מועד</th></tr>{rows}</table>
<h3>שאלות פתוחות</h3><ul>{lst(summary.get('open_questions') or [])}</ul>
<details><summary><b>התמלול המלא</b></summary>{tr}</details></div>"""


def run(client, audio_path, title, model_transcribe, model_summary, out_dir="תוצאות"):
    date = dt.date.today().isoformat()
    print("1. תמלול…")
    turns = transcribe(client, model_transcribe, audio_path)
    if not turns:
        raise SystemExit("לא זוהה דיבור בהקלטה")
    print(f"   {len(turns)} קטעים. 2. סיכום…")
    summary, people = summarize(client, model_summary, turns, title, date)
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    name = re.sub(r"[^\w֐-׿-]+", "_", summary.get("title") or title or "ישיבה").strip("_")[:60]
    files = [out / f"{date}_{name}_סיכום.docx", out / f"{date}_{name}_תמלול.docx", out / f"{date}_{name}_תמלול.txt"]
    summary_docx(summary, people, date, files[0])
    transcript_docx(turns, summary.get("title") or title, people, date, files[1])
    files[2].write_text(transcript_text(turns), encoding="utf-8-sig")
    print("3. הקבצים מוכנים.")
    return summary, turns, people, files
