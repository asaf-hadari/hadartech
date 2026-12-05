"""FastAPI app: order form, job API, and the scheduler that launches meeting bots."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, field_validator

from . import db
from .config import Settings, get_settings
from .launcher import BotLauncher
from .mailer import Mailer
from .pipeline import Pipeline
from .providers import ModelChoiceError, ModelRegistry
from .storage import StorageError, make_storage

log = logging.getLogger("meeting_scribe")
STATIC = Path(__file__).parent / "static"

MEETING_HOSTS = ("meet.google.com",)
MEET_CODE = re.compile(r"^/[a-z]{3}-[a-z]{4}-[a-z]{3}$|^/lookup/[A-Za-z0-9_-]+$|^/_meet/")


def build_pipeline(s: Settings) -> Pipeline:
    return Pipeline(
        settings=s,
        store=db.JobStore(s.database_path),
        launcher=BotLauncher(s.recordings_dir),
        models=ModelRegistry(s),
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
    transcription_engine: str | None = None  # e.g. "whisper:ivrit-ai/whisper-large-v3-turbo-ct2"; empty = default
    summary_model: str | None = None         # e.g. "bedrock:anthropic.claude-opus-5-5"; empty = default

    @field_validator("meeting_url")
    @classmethod
    def _meeting_url(cls, v: str) -> str:
        u = urlparse(v.strip())
        host = (u.hostname or "").lower()
        if u.scheme != "https" or host not in MEETING_HOSTS or not MEET_CODE.match(u.path):
            raise ValueError("יש להזין קישור לישיבת Google Meet, למשל https://meet.google.com/abc-defg-hij")
        return v.strip()


def public_job(job: dict) -> dict:
    out = {k: job[k] for k in ("id", "created_at", "updated_at", "meeting_url", "title", "requester_name",
                               "requester_email", "folder", "join_at", "status", "folder_link", "error",
                               "transcription_engine", "summary_model")}
    out["summary"] = json.loads(job["summary_json"]) if job.get("summary_json") else None
    return out


def create_app(pipeline: Pipeline | None = None, settings: Settings | None = None,
               start_poller: bool = True) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pipeline = pipeline or build_pipeline(settings)
        task = None
        if start_poller:
            app.state.pipeline.resume()

            async def scheduler_loop():
                while True:
                    try:
                        await asyncio.to_thread(app.state.pipeline.tick)
                    except Exception:  # noqa: BLE001
                        log.exception("scheduler tick failed")
                    await asyncio.sleep(settings.scheduler_interval_seconds)
            task = asyncio.create_task(scheduler_loop())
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

        try:
            engine = p.models.resolve("transcription", req.transcription_engine)
            model = p.models.resolve("summary", req.summary_model)
        except ModelChoiceError as e:
            raise HTTPException(422, str(e)) from e

        join_at = None
        if req.join_at and req.join_at > datetime.now(timezone.utc if req.join_at.tzinfo else None):
            join_at = req.join_at.astimezone(timezone.utc).isoformat()
        job = p.store.create(meeting_url=req.meeting_url, title=req.title, requester_name=req.requester_name,
                             requester_email=str(req.requester_email), folder=folder, join_at=join_at,
                             transcription_engine=engine, summary_model=model)
        return public_job(p.store.get(job["id"]))

    @app.get("/api/options")
    def options(request: Request):
        return P(request).models.options()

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
        p.cancel(job)
        return public_job(p.store.get(job_id))

    return app


def run() -> None:
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(), host="0.0.0.0", port=8000)


if __name__ == "__main__":
    run()
