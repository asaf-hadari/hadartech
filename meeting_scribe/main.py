"""FastAPI app: order form, job API, and the scheduler that launches meeting bots."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from pydantic import BaseModel, EmailStr, field_validator

from . import db
from .auth import auth_enabled, current_user, make_router
from .config import Settings, get_settings
from .launcher import BotLauncher
from .mailer import Mailer
from .pipeline import Pipeline
from .providers import ModelChoiceError, ModelRegistry
from .storage import StorageError, make_storage

log = logging.getLogger("meeting_scribe")
STATIC = Path(__file__).parent / "static"

MEETING_HOSTS = ("meet.google.com",)
MEET_CODE = re.compile(r"^/[a-z]{3}-[a-z]{4}-[a-z]{3}$|^/lookup/[A-Za-z0-9_-]+$|^/_meet/", re.I)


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
    requester_email: EmailStr | None = None  # ignored when signed in with Google (the user is the requester)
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


MERGE_WINDOW = timedelta(hours=3)  # same link within this window = the same meeting (links recur weekly)
CAPACITY_WINDOW = timedelta(hours=1)


def meeting_key(url: str) -> str:
    """meet.google.com/ABC-defg-hij?authuser=1 -> abc-defg-hij"""
    return urlparse(url).path.strip("/").lower()


def _effective_time(job: dict) -> datetime:
    return datetime.fromisoformat(job["join_at"] or job["created_at"])


class CancelRequest(BaseModel):
    email: str | None = None  # with several subscribers: remove only this person


def public_job(job: dict, store: db.JobStore | None = None) -> dict:
    out = {k: job[k] for k in ("id", "created_at", "updated_at", "meeting_url", "title", "requester_name",
                               "requester_email", "folder", "join_at", "status", "folder_link", "error",
                               "transcription_engine", "summary_model")}
    out["summary"] = json.loads(job["summary_json"]) if job.get("summary_json") else None
    if store:
        out["subscribers"] = [{"email": x["email"], "name": x["name"]} for x in store.subscribers(job["id"])]
    return out


def create_app(pipeline: Pipeline | None = None, settings: Settings | None = None,
               start_poller: bool = True, auth_router=None) -> FastAPI:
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
    if auth_enabled(settings) and not settings.session_secret:
        log.warning("SESSION_SECRET not set – users will have to sign in again after every restart")
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret or secrets.token_urlsafe(32),
                       session_cookie="scribe_session", max_age=30 * 24 * 3600, same_site="lax",
                       https_only=settings.public_base_url.startswith("https://"))
    if auth_enabled(settings):
        app.include_router(auth_router or make_router(settings))
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def user_of(request: Request) -> dict | None:
        return current_user(request, settings)

    def P(request: Request) -> Pipeline:
        return request.app.state.pipeline

    @app.get("/")
    def index(request: Request):
        if auth_enabled(settings) and not request.session.get("user"):
            return RedirectResponse("/auth/login")
        return FileResponse(STATIC / "index.html")

    # PWA files must be served from the site root to control the whole app.
    @app.get("/manifest.webmanifest")
    def manifest():
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/sw.js")
    def service_worker():
        return FileResponse(STATIC / "sw.js", media_type="text/javascript")

    @app.get("/api/me")
    def me(request: Request):
        user = user_of(request)
        return {"auth": auth_enabled(settings), "user": user}

    @app.get("/healthz")
    def health():
        return {"ok": True}

    @app.post("/api/jobs", status_code=201)
    def create_job(req: JobRequest, request: Request):
        p = P(request)
        user = user_of(request)
        if user:
            req.requester_email, req.requester_name = user["email"], user["name"] or req.requester_name
        if not req.requester_email:
            raise HTTPException(422, "יש להזין כתובת מייל")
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

        now = datetime.now(timezone.utc)
        join_at = None
        if req.join_at:
            when = req.join_at if req.join_at.tzinfo else req.join_at.astimezone()
            if when > now:
                join_at = when.astimezone(timezone.utc).isoformat()
        when = datetime.fromisoformat(join_at) if join_at else now
        key = meeting_key(req.meeting_url)
        email = str(req.requester_email)

        # Someone already ordered this meeting -> one bot, one summary, one more recipient.
        same = [j for j in p.store.active_for_meeting(key)
                if j["status"] == db.IN_CALL or abs(_effective_time(j) - when) <= MERGE_WINDOW]
        if same:
            job = min(same, key=lambda j: abs(_effective_time(j) - when))
            p.store.add_subscriber(job["id"], email, req.requester_name, folder)
            if job["status"] == db.SCHEDULED and job["join_at"] and (join_at is None or join_at < job["join_at"]):
                p.store.update(job["id"], join_at=join_at)  # join at the earliest time anyone asked for
            out = public_job(p.store.get(job["id"]), p.store)
            out["merged"] = True
            out["notice"] = "הבוט כבר מוזמן לישיבה הזו – הסיכום יישלח גם אליך ויישמר גם בתיקיה שבחרת"
            if (job["transcription_engine"], job["summary_model"]) != (engine, model):
                out["notice"] += " (ייעשה שימוש במודלים שנבחרו בהזמנה הראשונה)"
            return out

        busy = [j for j in p.store.by_status(db.SCHEDULED, db.IN_CALL)
                if j["status"] == db.IN_CALL or abs(_effective_time(j) - when) <= CAPACITY_WINDOW]
        job = p.store.create(meeting_url=req.meeting_url, title=req.title, requester_name=req.requester_name,
                             requester_email=email, folder=folder, join_at=join_at,
                             transcription_engine=engine, summary_model=model, meeting_key=key)
        out = public_job(p.store.get(job["id"]), p.store)
        out["merged"] = False
        if len(busy) >= settings.max_concurrent_bots:
            out["notice"] = (f"שימו לב: בשעה הזו כבר מתוכננות {len(busy)} ישיבות והשרת מוגדר ל-"
                             f"{settings.max_concurrent_bots} בוטים במקביל – הבוט עלול להצטרף באיחור")
        return out

    @app.get("/api/options")
    def options(request: Request):
        user_of(request)
        return P(request).models.options()

    @app.get("/api/jobs")
    def list_jobs(request: Request):
        store = P(request).store
        user = user_of(request)
        jobs = store.recent()
        if user:  # each user sees only the meetings they ordered
            jobs = [j for j in jobs if any(x["email"] == user["email"] for x in store.subscribers(j["id"]))]
        return [public_job(j, store) for j in jobs]

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str, request: Request):
        store = P(request).store
        user = user_of(request)
        job = store.get(job_id)
        if not job or (user and all(x["email"] != user["email"] for x in store.subscribers(job_id))):
            raise HTTPException(404)
        return public_job(job, store)

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, request: Request, body: CancelRequest | None = None):
        p = P(request)
        user = user_of(request)
        job = p.store.get(job_id)
        if not job or (user and all(x["email"] != user["email"] for x in p.store.subscribers(job_id))):
            raise HTTPException(404)
        if user:
            body = CancelRequest(email=user["email"])
        if job["status"] not in (db.SCHEDULED, db.IN_CALL):
            raise HTTPException(409, "לא ניתן לבטל בשלב זה")
        result = p.cancel(job, body.email if body else None)
        out = public_job(p.store.get(job_id), p.store)
        out["result"] = result
        return out

    return app


def run() -> None:
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(), host="0.0.0.0", port=8000)


if __name__ == "__main__":
    run()
