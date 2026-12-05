"""One bot = one process:  python -m meeting_scribe.bot.worker --url URL --out DIR

Starts its own virtual display (Xvfb) unless DISPLAY is set, runs MeetBot, and writes
DIR/result.json. Graceful stop: create DIR/STOP (or send SIGTERM) – the bot leaves the call
and the recording is kept.
"""
from __future__ import annotations

import argparse
import contextlib
import logging
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from ..config import get_settings
from .meet import BotConfig, MeetBot, MeetSelectors

STOP_FILE = "STOP"


@contextlib.contextmanager
def virtual_display():
    if os.environ.get("DISPLAY"):
        yield os.environ["DISPLAY"]
        return
    r, w = os.pipe()
    proc = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "1280x800x24", "-nolisten", "tcp"],
                            pass_fds=(w,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(w)
    try:
        num = os.read(r, 16).decode().strip()
        os.close(r)
        if not num:
            raise RuntimeError("Xvfb failed to start")
        os.environ["DISPLAY"] = f":{num}"
        yield os.environ["DISPLAY"]
    finally:
        os.environ.pop("DISPLAY", None)
        proc.terminate()
        proc.wait(timeout=10)


def bot_config_from_settings() -> BotConfig:
    s = get_settings()
    sel = MeetSelectors()
    if s.meet_speaking_selector:
        sel.speaking = s.meet_speaking_selector
    if s.meet_tile_name_selector:
        sel.tile_name = s.meet_tile_name_selector
    return BotConfig(display_name=s.bot_name, profile_dir=s.bot_profile_dir,
                     chrome_executable=s.chrome_executable, lobby_timeout=s.bot_lobby_timeout,
                     wait_for_others=s.bot_wait_for_others, alone_timeout=s.bot_alone_timeout,
                     max_duration=s.bot_max_duration, announce_text=s.bot_announce_text, selectors=sel)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=out / "bot.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    def watch_stop_file():
        while not stop.is_set():
            if (out / STOP_FILE).exists():
                stop.set()
            time.sleep(1)
    threading.Thread(target=watch_stop_file, daemon=True).start()

    with virtual_display():
        MeetBot(a.url, out, bot_config_from_settings(), stop).run()


if __name__ == "__main__":
    main()
