"""Starts and tracks bot worker processes (one per meeting).

Bots run in their own process session, so they survive a restart of the web app; state is kept
on disk in recordings_dir/<job_id>/ (pid, result.json, audio.flac, speakers.json).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from .bot.worker import STOP_FILE


class BotLauncher:
    def __init__(self, recordings_dir: str):
        self.root = Path(recordings_dir)
        self._procs: dict[str, subprocess.Popen] = {}

    def out_dir(self, job_id: str) -> Path:
        return self.root / job_id

    def start(self, job_id: str, meeting_url: str) -> None:
        out = self.out_dir(job_id)
        out.mkdir(parents=True, exist_ok=True)
        log = open(out / "worker.out", "ab")
        proc = subprocess.Popen(
            [sys.executable, "-m", "meeting_scribe.bot.worker", "--url", meeting_url, "--out", str(out)],
            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        (out / "pid").write_text(str(proc.pid))
        self._procs[job_id] = proc

    def is_running(self, job_id: str) -> bool:
        proc = self._procs.get(job_id)
        if proc is not None:
            return proc.poll() is None
        pid_file = self.out_dir(job_id) / "pid"  # started before an app restart
        if not pid_file.exists():
            return False
        try:
            os.kill(int(pid_file.read_text()), 0)
            return True
        except (ProcessLookupError, ValueError, PermissionError):
            return False

    def running_count(self, job_ids: list[str]) -> int:
        return sum(self.is_running(j) for j in job_ids)

    def result(self, job_id: str) -> dict | None:
        """None while the bot is running; afterwards its result (or a crash description)."""
        if self.is_running(job_id):
            return None
        self._procs.pop(job_id, None)
        f = self.out_dir(job_id) / "result.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))
        return {"ok": False, "reason": "bot process exited without a result (see worker.out)"}

    def stop(self, job_id: str) -> None:
        out = self.out_dir(job_id)
        out.mkdir(parents=True, exist_ok=True)
        (out / STOP_FILE).touch()
