"""Job state machine: reacts to Recall webhooks (or polling) and runs post-meeting processing."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from . import db
from .config import Settings
from .documents import build_outputs
from .mailer import Mailer, failure_email, render_email
from .recall import RecallClient, bot_recording_id, bot_status
from .storage import Storage
from .summarizer import Summarizer
from .transcript import parse_transcript, speakers, to_text

log = logging.getLogger(__name__)

IN_CALL_CODES = {"in_call_not_recording", "in_call_recording", "in_waiting_room", "joining_call",
                 "recording_permission_allowed"}
FATAL_CODES = {"fatal"}
DONE_CODES = {"done"}


@dataclass
class Pipeline:
    settings: Settings
    store: db.JobStore
    recall: RecallClient
    summarizer: Summarizer
    storage: Storage
    mailer: Mailer

    # -- events ------------------------------------------------------------------
    def on_bot_status(self, bot_id: str, code: str, sub_code: str | None = None) -> None:
        job = self.store.by_bot(bot_id)
        if not job:
            log.warning("status %s for unknown bot %s", code, bot_id)
            return
        if code in IN_CALL_CODES and job["status"] == db.SCHEDULED:
            self.store.update(job["id"], status=db.IN_CALL)
        elif code in DONE_CODES:
            self._start_transcription(job)
        elif code in FATAL_CODES:
            self._fail(job, f"הבוט לא הצליח להצטרף/להקליט ({sub_code or code})")

    def on_transcript_status(self, transcript_id: str, code: str) -> None:
        job = self.store.by_transcript(transcript_id)
        if not job:
            log.warning("transcript event for unknown transcript %s", transcript_id)
            return
        if code == "done":
            self.process(job["id"])
        elif code == "failed":
            self._fail(job, "התמלול נכשל בצד ספק התמלול")

    # -- steps ---------------------------------------------------------------------
    def _start_transcription(self, job: dict) -> None:
        if not self.store.transition(job["id"], (db.SCHEDULED, db.IN_CALL), db.TRANSCRIBING):
            return  # already handled (webhook + poller race)
        try:
            bot = self.recall.get_bot(job["bot_id"])
            recording_id = bot_recording_id(bot)
            if not recording_id:
                raise RuntimeError("לא נמצאה הקלטה – ייתכן שהבוט לא הוכנס לישיבה")
            t = self.recall.create_transcript(recording_id, self.settings.transcription_language)
            self.store.update(job["id"], recording_id=recording_id, transcript_id=t["id"])
        except Exception as e:  # noqa: BLE001
            log.exception("starting transcription failed")
            self._fail(job, str(e))

    def process(self, job_id: str) -> None:
        """Download transcript, summarize, save files, email. Idempotent via state transition."""
        if not self.store.transition(job_id, (db.TRANSCRIBING,), db.PROCESSING):
            return
        job = self.store.get(job_id)
        try:
            transcript = self.recall.get_transcript(job["transcript_id"])
            raw = self.recall.download_transcript(transcript)
            turns = parse_transcript(raw)
            if not turns:
                raise RuntimeError("לא זוהה דיבור בהקלטה")
            participants = speakers(turns)
            meeting_date = (job.get("join_at") or job["created_at"])[:10]
            lang = self.settings.output_language

            summary = self.summarizer.summarize(
                to_text(turns), meeting_title=job.get("title") or "", participants=participants,
                meeting_date=meeting_date)
            files = build_outputs(job=job, turns=turns, raw_transcript=raw, summary=summary,
                                  participants=participants, meeting_date=meeting_date, lang=lang)
            link = self.storage.save(job["folder"], files, requester_email=job["requester_email"])
            self.store.update(job_id, folder_link=link, summary_json=summary)

            subject, text, body_html = render_email(job, summary, link, participants, meeting_date, lang)
            self.mailer.send(job["requester_email"], subject, text, body_html, attachments=[files[0]])
            self.store.update(job_id, status=db.COMPLETED, error=None)
            log.info("job %s completed -> %s", job_id, link)
        except Exception as e:  # noqa: BLE001
            log.exception("processing job %s failed", job_id)
            self._fail(self.store.get(job_id), str(e))

    def _fail(self, job: dict, error: str) -> None:
        if job["status"] in (db.FAILED, db.COMPLETED):
            return
        self.store.update(job["id"], status=db.FAILED, error=error)
        try:
            self.mailer.send(job["requester_email"], *failure_email(job, error))
        except Exception:  # noqa: BLE001
            log.exception("could not send failure email for job %s", job["id"])

    # -- fallback polling -----------------------------------------------------------------
    def poll_once(self) -> None:
        """Catch up on jobs whose webhooks were missed (e.g. server was down)."""
        for job in self.store.active():
            try:
                if job["status"] in (db.SCHEDULED, db.IN_CALL) and job["bot_id"]:
                    bot = self.recall.get_bot(job["bot_id"])
                    self.on_bot_status(job["bot_id"], bot_status(bot))
                elif job["status"] == db.TRANSCRIBING and job["transcript_id"]:
                    t = self.recall.get_transcript(job["transcript_id"])
                    code = (t.get("status") or {}).get("code", "")
                    self.on_transcript_status(job["transcript_id"], code)
            except Exception:  # noqa: BLE001
                log.exception("polling job %s failed", job["id"])
