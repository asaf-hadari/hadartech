"""End-to-end test of the real bot process (Chrome + Xvfb + PulseAudio + ffmpeg)
against a local imitation of Google Meet. Skipped when those tools are missing."""
import json
import shutil
import subprocess
import threading
import time
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

import pytest

from meeting_scribe.launcher import BotLauncher

pytestmark = pytest.mark.skipif(
    not all(shutil.which(t) for t in ("Xvfb", "pulseaudio", "pactl", "ffmpeg")),
    reason="needs Xvfb, PulseAudio and ffmpeg")

FAKE_MEET = Path(__file__).parent / "fake_meet"


@pytest.fixture
def meet_server():
    events = []

    class H(SimpleHTTPRequestHandler):
        def do_POST(self):
            events.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), partial(H, directory=str(FAKE_MEET)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/index.html", events
    srv.shutdown()


@pytest.fixture
def bot_env(monkeypatch):
    monkeypatch.setenv("BOT_ALONE_TIMEOUT", "3")
    monkeypatch.setenv("BOT_WAIT_FOR_OTHERS", "30")
    monkeypatch.setenv("BOT_LOBBY_TIMEOUT", "20")
    monkeypatch.setenv("BOT_NAME", "מתמלל ישיבות")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    if shutil.which("google-chrome"):
        monkeypatch.setenv("CHROME_EXECUTABLE", shutil.which("google-chrome"))


def wait_result(launcher, job_id, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = launcher.result(job_id)
        if res is not None:
            return res
        time.sleep(1)
    raise AssertionError("bot did not finish; log:\n" + (launcher.out_dir(job_id) / "bot.log").read_text())


def mean_volume(path: Path) -> float:
    out = subprocess.run(["ffmpeg", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return float(out.split("mean_volume:")[1].split("dB")[0])


def test_bot_joins_records_and_tracks_speakers(tmp_path, meet_server, bot_env):
    url, events = meet_server
    launcher = BotLauncher(str(tmp_path))
    launcher.start("job1", url)
    res = wait_result(launcher, "job1")
    out = launcher.out_dir("job1")
    assert res["ok"], res
    assert res["reason"] == "everyone left"
    assert sorted(res["participants"]) == ["דנה כהן", "יוסי לוי"]  # bot's own tile excluded

    join = next(e for e in events if "name" in e)
    assert join == {"name": "מתמלל ישיבות", "mic_off": True, "cam_off": True}
    assert any("מוקלטת" in e.get("chat", "") for e in events)  # consent announcement in chat

    audio = out / "audio.flac"
    assert audio.stat().st_size > 10_000 and mean_volume(audio) > -50  # meeting audio was captured

    speaking = json.loads((out / "speakers.json").read_text())
    starts = {tuple(e["speaking"]): e["t"] for e in speaking if e["speaking"]}
    assert set(starts) == {("דנה כהן",), ("יוסי לוי",)}
    assert 2.5 <= starts[("יוסי לוי",)] - starts[("דנה כהן",)] <= 3.5  # 3 s apart in the script


def test_stop_file_makes_bot_leave_and_keep_recording(tmp_path, meet_server, bot_env):
    url, _ = meet_server
    launcher = BotLauncher(str(tmp_path))
    launcher.start("job2", url + "?stay=1")
    time.sleep(12)
    launcher.stop("job2")
    res = wait_result(launcher, "job2", timeout=30)
    assert res["ok"] and res["reason"] == "stopped"
    assert (launcher.out_dir("job2") / "audio.flac").stat().st_size > 0
