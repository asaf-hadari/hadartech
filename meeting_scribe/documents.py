"""Build the output files: summary DOCX, transcript DOCX, transcript TXT and raw JSON."""
from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from .transcript import Turn, fmt_time, to_text

RTL_LANGS = {"he", "ar", "fa", "yi"}

LABELS = {
    "he": {
        "summary": "סיכום ישיבה", "date": "תאריך", "participants": "משתתפים",
        "requested_by": "הוזמן על ידי", "exec": "תקציר", "topics": "נושאים שנדונו",
        "decisions": "החלטות", "actions": "משימות לביצוע", "task": "משימה",
        "owner": "אחראי", "due": "מועד", "notes": "הערות", "open": "שאלות פתוחות",
        "next": "צעדים הבאים", "transcript": "תמלול ישיבה", "none": "אין",
        "models": "תומלל באמצעות {t} · סוכם באמצעות {s} · סיכום אוטומטי – מומלץ לעבור עליו",
    },
    "en": {
        "summary": "Meeting Summary", "date": "Date", "participants": "Participants",
        "requested_by": "Requested by", "exec": "Overview", "topics": "Topics discussed",
        "decisions": "Decisions", "actions": "Action items", "task": "Task",
        "owner": "Owner", "due": "Due", "notes": "Notes", "open": "Open questions",
        "next": "Next steps", "transcript": "Meeting Transcript", "none": "None",
        "models": "Transcribed with {t} · summarized with {s} · automatic summary – please review",
    },
}


@dataclass
class OutputFile:
    name: str
    content: bytes
    mime: str


def labels(lang: str) -> dict[str, str]:
    return LABELS.get(lang, LABELS["en"])


def safe_name(s: str, max_len: int = 60) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", s).strip(" .")
    return re.sub(r"\s+", "_", s)[:max_len] or "meeting"


def _set_rtl(doc: Document) -> None:
    """Make every paragraph and run right-to-left (and tables RTL)."""
    for p in doc.paragraphs + [p for t in doc.tables for row in t.rows for c in row.cells for p in c.paragraphs]:
        ppr = p._p.get_or_add_pPr()
        if ppr.find(qn("w:bidi")) is None:
            ppr.append(OxmlElement("w:bidi"))
        for r in p.runs:
            rpr = r._r.get_or_add_rPr()
            if rpr.find(qn("w:rtl")) is None:
                rpr.append(OxmlElement("w:rtl"))
    for t in doc.tables:
        tblpr = t._tbl.tblPr
        if tblpr.find(qn("w:bidiVisual")) is None:
            tblpr.append(OxmlElement("w:bidiVisual"))


def _new_doc() -> Document:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(11)
    style.element.rPr.rFonts.set(qn("w:cs"), "Arial")  # complex-script (Hebrew) font
    return doc


def _save(doc: Document, rtl: bool) -> bytes:
    if rtl:
        _set_rtl(doc)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def summary_docx(summary: dict, *, job: dict, participants: list[str], meeting_date: str, lang: str) -> bytes:
    L = labels(lang)
    doc = _new_doc()
    doc.add_heading(f"{L['summary']}: {summary.get('title') or job.get('title') or ''}", 0)
    doc.add_paragraph(f"{L['date']}: {meeting_date}")
    doc.add_paragraph(f"{L['participants']}: {', '.join(participants)}")
    doc.add_paragraph(f"{L['requested_by']}: {job.get('requester_name') or job['requester_email']}")

    doc.add_heading(L["exec"], 1)
    doc.add_paragraph(summary.get("executive_summary", ""))

    if summary.get("topics"):
        doc.add_heading(L["topics"], 1)
        for t in summary["topics"]:
            doc.add_heading(t["topic"], 2)
            doc.add_paragraph(t["summary"])

    doc.add_heading(L["decisions"], 1)
    for d in summary.get("decisions") or [L["none"]]:
        doc.add_paragraph(d, style="List Bullet")

    doc.add_heading(L["actions"], 1)
    items = summary.get("action_items") or []
    if items:
        table = doc.add_table(rows=1, cols=5)
        table.style = "Table Grid"
        table.autofit = False
        widths = [Cm(1), Cm(6.8), Cm(2.8), Cm(2.4), Cm(3)]  # the task gets the room
        for cell, h in zip(table.rows[0].cells, ["#", L["task"], L["owner"], L["due"], L["notes"]]):
            cell.text = h
            for run in cell.paragraphs[0].runs:
                run.bold = True
        for i, a in enumerate(items, 1):
            row = table.add_row().cells
            for cell, v in zip(row, [str(i), a["task"], a["owner"], a["due"], a["notes"]]):
                cell.text = v
        for col, w in zip(table.columns, widths):  # grid (LibreOffice, Google Docs) + cells (Word)
            col.width = w
            for cell in col.cells:
                cell.width = w
    else:
        doc.add_paragraph(L["none"])

    if summary.get("open_questions"):
        doc.add_heading(L["open"], 1)
        for q in summary["open_questions"]:
            doc.add_paragraph(q, style="List Bullet")

    if summary.get("next_steps"):
        doc.add_heading(L["next"], 1)
        doc.add_paragraph(summary["next_steps"])

    if job.get("transcription_engine") or job.get("summary_model"):
        note = doc.add_paragraph(L["models"].format(t=job.get("transcription_engine") or "-",
                                                    s=job.get("summary_model") or "-"))
        note.runs[0].font.size = Pt(8)
    return _save(doc, lang in RTL_LANGS)


def transcript_docx(turns: list[Turn], *, title: str, meeting_date: str, participants: list[str], lang: str) -> bytes:
    L = labels(lang)
    doc = _new_doc()
    doc.add_heading(f"{L['transcript']}: {title}", 0)
    doc.add_paragraph(f"{L['date']}: {meeting_date}")
    doc.add_paragraph(f"{L['participants']}: {', '.join(participants)}")
    for t in turns:
        p = doc.add_paragraph()
        p.add_run(f"[{fmt_time(t.start)}] {t.speaker}: ").bold = True
        p.add_run(t.text)
    return _save(doc, lang in RTL_LANGS)


def build_outputs(*, job: dict, turns: list[Turn], raw_transcript: list[dict], summary: dict,
                  participants: list[str], meeting_date: str, lang: str) -> list[OutputFile]:
    title = summary.get("title") or job.get("title") or "meeting"
    base = f"{meeting_date}_{safe_name(title)}"
    docx = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return [
        OutputFile(f"{base}_סיכום.docx" if lang == "he" else f"{base}_summary.docx",
                   summary_docx(summary, job=job, participants=participants, meeting_date=meeting_date, lang=lang), docx),
        OutputFile(f"{base}_תמלול.docx" if lang == "he" else f"{base}_transcript.docx",
                   transcript_docx(turns, title=title, meeting_date=meeting_date, participants=participants, lang=lang), docx),
        OutputFile(f"{base}_transcript.txt", to_text(turns).encode("utf-8-sig"), "text/plain"),
        OutputFile(f"{base}_raw.json", json.dumps(
            {"summary": summary, "transcript": raw_transcript}, ensure_ascii=False, indent=2).encode(), "application/json"),
    ]
