"""Meeting summary + action items – with whichever text model the organization chose."""
from __future__ import annotations

LANG_NAMES = {"he": "Hebrew", "en": "English", "ar": "Arabic", "ru": "Russian"}

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "Short meeting title"},
        "executive_summary": {"type": "string", "description": "3-6 sentence overview"},
        "topics": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"topic": {"type": "string"}, "summary": {"type": "string"}},
                "required": ["topic", "summary"],
                "additionalProperties": False,
            },
        },
        "decisions": {"type": "array", "items": {"type": "string"}},
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "task": {"type": "string"},
                    "owner": {"type": "string", "description": "Speaker name, or empty if not assigned"},
                    "due": {"type": "string", "description": "Due date as said in the meeting, or empty"},
                    "notes": {"type": "string"},
                },
                "required": ["task", "owner", "due", "notes"],
                "additionalProperties": False,
            },
        },
        "open_questions": {"type": "array", "items": {"type": "string"}},
        "next_steps": {"type": "string", "description": "Follow-up meeting or next steps, or empty"},
    },
    "required": ["title", "executive_summary", "topics", "decisions", "action_items",
                 "open_questions", "next_steps"],
    "additionalProperties": False,
}

SYSTEM = """You write minutes for an organization's online meetings from a speaker-labeled transcript.
Write everything in {language}. Be faithful to the transcript: do not invent decisions, owners or dates.
- Decisions: only things the participants actually agreed on.
- Action items: concrete tasks someone committed to or was asked to do. Use the speaker's name as
  the owner when it is clear; leave owner/due empty when the meeting did not specify them.
- Open questions: issues raised but left unresolved.
Automatic transcription may contain errors; infer the intended meaning where it is obvious,
and do not quote garbled text."""

_DEFAULTS = {"title": "", "executive_summary": "", "topics": [], "decisions": [], "action_items": [],
             "open_questions": [], "next_steps": ""}


def normalize(summary: dict) -> dict:
    """Models without strict schema support may omit fields – fill them so documents never break."""
    out = {k: summary.get(k, v) for k, v in _DEFAULTS.items()}
    out["action_items"] = [{"task": str(a.get("task", "")), "owner": str(a.get("owner", "") or ""),
                            "due": str(a.get("due", "") or ""), "notes": str(a.get("notes", "") or "")}
                           for a in out["action_items"] if isinstance(a, dict)]
    out["topics"] = [t for t in out["topics"] if isinstance(t, dict) and "topic" in t and "summary" in t]
    return out


class Summarizer:
    def __init__(self, model, language: str = "he"):
        self.model = model  # .generate_json(system, user, schema) -> dict
        self.language = LANG_NAMES.get(language, language)

    def summarize(self, transcript_text: str, *, meeting_title: str, participants: list[str],
                  meeting_date: str) -> dict:
        user = (f"Meeting: {meeting_title or '(untitled)'}\nDate: {meeting_date}\n"
                f"Participants: {', '.join(participants)}\n\n"
                f"<transcript>\n{transcript_text}\n</transcript>")
        return normalize(self.model.generate_json(SYSTEM.format(language=self.language), user, SUMMARY_SCHEMA))
