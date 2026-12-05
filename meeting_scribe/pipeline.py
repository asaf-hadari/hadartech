"""Job flow:  scheduled -> in_call (bot process) -> transcribing -> processing -> completed/failed.

tick() is called periodically by the web app: it starts bots whose meeting time has come and
collects bots that finished. Transcription + summary run on a single background worker thread.
"""
from __future__ import annotations

import json
import logging
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import db
from .align import assign_speakers
from .config import Settings
from .documents import OutputFile, build_outputs
from .launcher import BotLauncher
from .mailer import Mailer, failure_email, render_email
from .storage import Storage
from .providers import ModelRegistry
from .summarizer import Summarizer
from .transcript import parse_transcript, speakers, to_text

log = logging.getLogger(__name__)

# Bot outcomes -> message for the requester
BOT_REASONS = {
    "nobody joined": "אף משתתף לא הצטרף לישיבה",
    "not admitted (lobby timeout)": "הבוט לא הוכנס לישיבה – אף אחד לא אישר את בקשת ההצטרפות",
    "denied your request": "מארח הישיבה דחה את בקשת ההצטרפות של הבוט",
    "You can't join this video call": "Google Meet חסם את הבוט (ייתכן שהישיבה פתוחה רק למשתמשי הארגון)",
    "You can’t join this video call": "Google Meet חסם את הבוט (ייתכן שהישיבה פתוחה רק למשתמשי הארגון)",
    "No one responded to your request": "אף אחד לא אישר את כניסת הבוט לישיבה",
    "This meeting has ended": "הישיבה כבר הסתיימה",
    "Invalid video call name": "קישור הישיבה אינו תקין",
    "join button not found": "לא ניתן היה להצטרף לישיבה (מסך ההצטרפות לא זוהה)",
}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Pipeline:
    settings: Settings
    store: db.JobStore
    launcher: BotLauncher
    models: ModelRegistry
    storage: Storage
    mailer: Mailer
    executor: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(max_workers=1))

    # -- scheduling ----------------------------------------------------------------------
    def tick(self) -> None:
        in_call = self.store.by_status(db.IN_CALL)
        for job in in_call:
            res = self.launcher.result(job["id"])
            if res is not None:
                self._bot_finished(job, res)

        running = self.launcher.running_count([j["id"] for j in self.store.by_status(db.IN_CALL)])
        for job in self.store.by_status(db.SCHEDULED):
            if running >= self.settings.max_concurrent_bots:
                break
            if job["join_at"] and datetime.fromisoformat(job["join_at"]) > _now_utc():
                continue
            if self.store.transition(job["id"], (db.SCHEDULED,), db.IN_CALL):
                log.info("starting bot for job %s", job["id"])
                self.launcher.start(job["id"], job["meeting_url"])
                running += 1

    def resume(self) -> None:
        """After an app restart: re-queue jobs that were in the middle of processing."""
        for job in self.store.by_status(db.PROCESSING):
            self.store.update(job["id"], status=db.TRANSCRIBING)
        for job in self.store.by_status(db.TRANSCRIBING):
            self.executor.submit(self.transcribe_and_process, job["id"])

    def cancel(self, job: dict, email: str | None = None) -> str:
        """With several subscribers, a subscriber's cancel only removes them; otherwise cancels the bot."""
        subs = self.store.subscribers(job["id"])
        if email and len(subs) > 1 and self.store.remove_subscriber(job["id"], email):
            return "unsubscribed"
        if job["status"] == db.SCHEDULED and self.store.transition(job["id"], (db.SCHEDULED,), db.FAILED):
            self.store.update(job["id"], error="בוטל על ידי המשתמש")
        elif job["status"] == db.IN_CALL:
            self.launcher.stop(job["id"])  # bot leaves; what was recorded is still processed
        return "cancelled"

    # -- after the meeting ---------------------------------------------------------------
    def _bot_finished(self, job: dict, res: dict) -> None:
        reason = res.get("reason", "")
        if not res.get("ok") or reason == "nobody joined":
            self._fail(job, next((v for k, v in BOT_REASONS.items() if k in reason), reason or "הבוט נכשל"))
            return
        if self.store.transition(job["id"], (db.IN_CALL,), db.TRANSCRIBING):
            self.executor.submit(self.transcribe_and_process, job["id"])

    def transcribe_and_process(self, job_id: str) -> None:
        job = self.store.get(job_id)
        out = self.launcher.out_dir(job_id)
        try:
            transcriber = self.models.transcriber(job.get("transcription_engine"))
            words = transcriber.transcribe(str(out / "audio.flac"), self.settings.transcription_language)
            events_file = out / "speakers.json"
            events = json.loads(events_file.read_text(encoding="utf-8")) if events_file.exists() else []
            segments = assign_speakers(words, events, lag=self.settings.speaker_lag_seconds)
            (out / "segments.json").write_text(json.dumps(segments, ensure_ascii=False), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            log.exception("transcription failed for job %s", job_id)
            self._fail(job, f"התמלול נכשל: {e}")
            return
        self.process(job_id, segments)

    def process(self, job_id: str, segments: list[dict]) -> None:
        """Summarize, save files, email. Idempotent via state transition."""
        if not self.store.transition(job_id, (db.TRANSCRIBING,), db.PROCESSING):
            return
        job = self.store.get(job_id)
        try:
            turns = parse_transcript(segments)
            if not turns:
                raise RuntimeError("לא זוהה דיבור בהקלטה")
            participants = speakers(turns)
            meeting_date = (job.get("join_at") or job["created_at"])[:10]
            lang = self.settings.output_language

            subs = self.store.subscribers(job_id)
            job = {**job, "requester_name": ", ".join(x["name"] or x["email"] for x in subs)}
            summarizer = Summarizer(self.models.summary_model(job.get("summary_model")), lang)
            summary = summarizer.summarize(
                to_text(turns), meeting_title=job.get("title") or "", participants=participants,
                meeting_date=meeting_date)
            files = build_outputs(job=job, turns=turns, raw_transcript=segments, summary=summary,
                                  participants=participants, meeting_date=meeting_date, lang=lang)
            audio = self.launcher.out_dir(job_id) / "audio.flac"
            if self.settings.save_audio_to_folder and audio.exists():
                files.append(OutputFile(f"{meeting_date}_recording.flac", audio.read_bytes(), "audio/flac"))
            # One summary; saved once per distinct folder, each folder shared with the people who chose it.
            links: dict[str, str] = {}
            by_folder: dict[str, list[str]] = {}
            for sub in subs:
                by_folder.setdefault(sub["folder"], []).append(sub["email"])
            for folder, emails in by_folder.items():
                links[folder] = self.storage.save(folder, files, share_with=emails)
            self.store.update(job_id, folder_link=links[subs[0]["folder"]], summary_json=summary)

            sent_errors = []
            for sub in subs:
                link = links[sub["folder"]]
                self.store.set_subscriber_link(job_id, sub["email"], link)
                subject, text, body_html = render_email(job, summary, link, participants, meeting_date, lang)
                try:
                    self.mailer.send(sub["email"], subject, text, body_html, attachments=[files[0]])
                except Exception as e:  # noqa: BLE001  one bad address must not block the others
                    log.exception("email to %s failed", sub["email"])
                    sent_errors.append(f"{sub['email']}: {e}")
            self.store.update(job_id, status=db.COMPLETED,
                              error=("שליחת מייל נכשלה: " + "; ".join(sent_errors)) if sent_errors else None)
            if not self.settings.keep_audio:
                shutil.rmtree(self.launcher.out_dir(job_id), ignore_errors=True)
            log.info("job %s completed -> %s", job_id, link)
        except Exception as e:  # noqa: BLE001
            log.exception("processing job %s failed", job_id)
            self._fail(self.store.get(job_id), str(e))

    def _fail(self, job: dict, error: str) -> None:
        if job["status"] in (db.FAILED, db.COMPLETED):
            return
        self.store.update(job["id"], status=db.FAILED, error=error)
        for sub in self.store.subscribers(job["id"]):
            try:
                self.mailer.send(sub["email"], *failure_email(job, error))
            except Exception:  # noqa: BLE001
                log.exception("could not send failure email to %s", sub["email"])
