"""Tiny SQLite job store (one table). Safe for a single app instance."""
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Job lifecycle
SCHEDULED = "scheduled"          # waiting for the meeting's start time
IN_CALL = "in_call"              # bot process running: joining / in the meeting, recording
TRANSCRIBING = "transcribing"    # meeting ended, speech-to-text running
PROCESSING = "processing"        # summarizing, saving files, emailing
COMPLETED = "completed"
FAILED = "failed"

_COLUMNS = (
    "id", "created_at", "updated_at", "meeting_url", "title", "requester_name",
    "requester_email", "folder", "join_at", "status", "bot_id", "recording_id",
    "transcript_id", "folder_link", "error", "summary_json", "transcription_engine", "summary_model",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JobStore:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._tx() as c:
            c.execute(
                """CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, created_at TEXT, updated_at TEXT,
                    meeting_url TEXT NOT NULL, title TEXT, requester_name TEXT,
                    requester_email TEXT NOT NULL, folder TEXT NOT NULL, join_at TEXT,
                    status TEXT NOT NULL, bot_id TEXT UNIQUE, recording_id TEXT,
                    transcript_id TEXT, folder_link TEXT, error TEXT, summary_json TEXT)"""
            )
            existing = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
            for col in ("transcription_engine", "summary_model"):  # added later – migrate old DBs
                if col not in existing:
                    c.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")

    @contextmanager
    def _tx(self):
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def create(self, **fields: Any) -> dict:
        job = {c: None for c in _COLUMNS}
        job.update(fields)
        job["id"] = job["id"] or uuid.uuid4().hex
        job["created_at"] = job["updated_at"] = _now()
        job["status"] = job["status"] or SCHEDULED
        with self._tx() as c:
            c.execute(
                f"INSERT INTO jobs ({','.join(_COLUMNS)}) VALUES ({','.join('?' * len(_COLUMNS))})",
                [job[k] for k in _COLUMNS],
            )
        return job

    def update(self, job_id: str, **fields: Any) -> None:
        if "summary_json" in fields and not isinstance(fields["summary_json"], (str, type(None))):
            fields["summary_json"] = json.dumps(fields["summary_json"], ensure_ascii=False)
        fields["updated_at"] = _now()
        sets = ", ".join(f"{k}=?" for k in fields)
        with self._tx() as c:
            c.execute(f"UPDATE jobs SET {sets} WHERE id=?", [*fields.values(), job_id])

    def transition(self, job_id: str, from_states: tuple[str, ...], to_state: str) -> bool:
        """Atomically move a job between states; returns False if someone else already did."""
        q = ",".join("?" * len(from_states))
        with self._tx() as c:
            c.execute(
                f"UPDATE jobs SET status=?, updated_at=? WHERE id=? AND status IN ({q})",
                [to_state, _now(), job_id, *from_states],
            )
            return c.rowcount == 1

    def get(self, job_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return dict(row) if row else None

    def by_bot(self, bot_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM jobs WHERE bot_id=?", (bot_id,)).fetchone()
        return dict(row) if row else None

    def by_transcript(self, transcript_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM jobs WHERE transcript_id=?", (transcript_id,)).fetchone()
        return dict(row) if row else None

    def recent(self, limit: int = 100) -> list[dict]:
        rows = self._conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def by_status(self, *states: str) -> list[dict]:
        q = ",".join("?" * len(states))
        rows = self._conn.execute(
            f"SELECT * FROM jobs WHERE status IN ({q}) ORDER BY COALESCE(join_at, created_at)", states)
        return [dict(r) for r in rows]
