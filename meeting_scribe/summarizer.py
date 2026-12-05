"""Meeting summary + action items with Claude (structured JSON output)."""
from __future__ import annotations

import json

import anthropic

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
                "properties": {
                    "topic": {"type": "string"},
                    "summary": {"type": "string"},
                },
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


class SummaryError(RuntimeError):
    pass


class Summarizer:
    def __init__(self, client: anthropic.Anthropic, model: str, effort: str, language: str = "he"):
        self._client = client
        self._model = model
        self._effort = effort
        self._language = LANG_NAMES.get(language, language)

    def summarize(self, transcript_text: str, *, meeting_title: str, participants: list[str],
                  meeting_date: str) -> dict:
        user = (
            f"Meeting: {meeting_title or '(untitled)'}\nDate: {meeting_date}\n"
            f"Participants: {', '.join(participants)}\n\n"
            f"<transcript>\n{transcript_text}\n</transcript>"
        )
        # Streaming: transcripts of long meetings are large and the answer can be long.
        with self._client.beta.messages.stream(
            model=self._model,
            max_tokens=32000,
            system=SYSTEM.format(language=self._language),
            messages=[{"role": "user", "content": user}],
            output_config={
                "effort": self._effort,
                "format": {"type": "json_schema", "schema": SUMMARY_SCHEMA},
            },
            # If the request is declined by a safety classifier, let the API retry it on
            # a suitable fallback model instead of failing the job.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            message = stream.get_final_message()

        if message.stop_reason == "refusal":
            raise SummaryError("Claude declined to summarize this transcript")
        if message.stop_reason == "max_tokens":
            raise SummaryError("Summary was cut off (max_tokens)")
        text = next((b.text for b in message.content if b.type == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise SummaryError(f"Invalid JSON from model: {e}") from e
