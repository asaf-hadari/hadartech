"""FastAPI app: order form, job API, Recall webhook receiver, fallback poller."""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import anthropic
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, field_validator

from . import db
from .config import Settings, get_settings
from .mailer import Mailer
from .pipeline import Pipeline
from .recall import RecallClient, verify_webhook
from .storage import StorageError, make_storage
from .summarizer import Summarizer

log = logging.getLogger("meeting_scribe")
STATIC = Path(__file__).parent / "static"

MEETING_HOSTS = ("zoom.us", "zoom.com", "teams.microsoft.com", "teams.live.com", "meet.google.com", "webex.com")


def build_pipeline(s: Settings) -> Pipeline:
    return Pipeline(
        settings=s,
        store=db.JobStore(s.database_path),
        recall=RecallClient(s.recall_api_key, s.recall_base_url),
        summarizer=Summarizer(anthropic.Anthropic(api_key=s.anthropic_api_key or None),
                              s.claude_model, s.claude_effort, s.output_language),
        storage=make_storage(s),
        mailer=Mailer(s),
    )


class JobRequest(BaseModel):
    meeting_url: str
    requester_email: EmailStr
    folder: str
    title: str = ""
    requester_name: str = ""
    join_at: datetime | None = None  # empty = join now

    @field_validator("meeting_url")
    @classmethod
    def _meeting_url(cls, v: str) -> str:
        u = urlparse(v.strip())
        host = (u.hostname or "").lower()
        if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in MEETING_HOSTS):
            raise ValueError("קישור לא נתמך – יש להזין קישור Zoom / Teams / Google Meet / Webex")
        return v.strip()


def public_job(job: dict) -> dict:
    out = {k: job[k] for k in ("id", "created_at", "updated_at", "meeting_url", "title", "requester_name",
                               "requester_email", "folder", "join_at", "status", "folder_link", "error")}
    out["summary"] = json.loads(job["summary_json"]) if job.get("summary_json") else None
    return out


def create_app(pipeline: Pipeline | None = None, settings: Settings | None = None,
               start_poller: bool = True) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pipeline = pipeline or build_pipeline(settings)
        task = None
        if start_poller and settings.poll_interval_seconds > 0:
            async def poll_loop():
                while True:
                    await asyncio.sleep(settings.poll_interval_seconds)
                    await asyncio.to_thread(app.state.pipeline.poll_once)
            task = asyncio.create_task(poll_loop())
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Meeting Scribe", lifespan=lifespan)

    def P(request: Request) -> Pipeline:
        return request.app.state.pipeline

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/healthz")
    def health():
        return {"ok": True}

    @app.post("/api/jobs", status_code=201)
    def create_job(req: JobRequest, request: Request):
        p = P(request)
        domain = req.requester_email.split("@")[1].lower()
        if settings.allowed_domains and domain not in settings.allowed_domains:
            raise HTTPException(403, "כתובת המייל אינה של הארגון")
        try:
            folder = p.storage.validate_folder(req.folder)
        except StorageError as e:
            raise HTTPException(422, str(e)) from e

        join_at = None
        if req.join_at and req.join_at > datetime.now(timezone.utc if req.join_at.tzinfo else None):
            join_at = req.join_at.astimezone(timezone.utc).isoformat()
        job = p.store.create(meeting_url=req.meeting_url, title=req.title, requester_name=req.requester_name,
                             requester_email=str(req.requester_email), folder=folder, join_at=join_at)
        try:
            bot = p.recall.create_bot(req.meeting_url, bot_name=settings.bot_name, join_at=join_at,
                                      metadata={"job_id": job["id"]})
        except Exception as e:  # noqa: BLE001
            p.store.update(job["id"], status=db.FAILED, error=f"יצירת הבוט נכשלה: {e}")
            raise HTTPException(502, "לא ניתן לשלוח את הבוט לישיבה כרגע") from e
        p.store.update(job["id"], bot_id=bot["id"])
        return public_job(p.store.get(job["id"]))

    @app.get("/api/jobs")
    def list_jobs(request: Request):
        return [public_job(j) for j in P(request).store.recent()]

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str, request: Request):
        job = P(request).store.get(job_id)
        if not job:
            raise HTTPException(404)
        return public_job(job)

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, request: Request):
        p = P(request)
        job = p.store.get(job_id)
        if not job:
            raise HTTPException(404)
        if job["status"] not in (db.SCHEDULED, db.IN_CALL):
            raise HTTPException(409, "לא ניתן לבטל בשלב זה")
        if job["status"] == db.SCHEDULED:
            p.recall.delete_bot(job["bot_id"])
            p.store.update(job_id, status=db.FAILED, error="בוטל על ידי המשתמש")
        else:
            p.recall.leave_call(job["bot_id"])  # bot leaves; transcript still produced
        return public_job(p.store.get(job_id))

    @app.post("/webhooks/recall")
    async def recall_webhook(request: Request, background: BackgroundTasks):
        body = await request.body()
        if settings.recall_webhook_secret and not verify_webhook(
                settings.recall_webhook_secret, dict(request.headers), body):
            raise HTTPException(401, "bad signature")
        evt = json.loads(body)
        event, data = evt.get("event", ""), evt.get("data") or {}
        p = P(request)
        if event.startswith("bot."):
            bot_id = (data.get("bot") or {}).get("id")
            code = (data.get("data") or {}).get("code") or event.removeprefix("bot.")
            sub = (data.get("data") or {}).get("sub_code")
            if bot_id:
                background.add_task(p.on_bot_status, bot_id, code, sub)
        elif event.startswith("transcript."):
            tid = (data.get("transcript") or {}).get("id")
            if tid:
                background.add_task(p.on_transcript_status, tid, event.removeprefix("transcript."))
        return {"ok": True}

    return app


def run() -> None:
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(), host="0.0.0.0", port=8000)


if __name__ == "__main__":
    run()
