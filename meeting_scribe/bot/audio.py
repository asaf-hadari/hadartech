"""Audio capture: Chrome plays the meeting into a private PulseAudio null-sink,
ffmpeg records that sink's monitor to a 16 kHz mono FLAC file."""
from __future__ import annotations

import logging
import shutil
import signal
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)


def _pactl(*args: str) -> str:
    return subprocess.run(["pactl", *args], check=True, capture_output=True, text=True).stdout.strip()


def ensure_pulseaudio() -> None:
    if not shutil.which("pulseaudio"):
        raise RuntimeError("PulseAudio is not installed")
    if subprocess.run(["pulseaudio", "--check"]).returncode != 0:
        subprocess.run(["pulseaudio", "-D", "--exit-idle-time=-1"], check=True)
        for _ in range(50):
            if subprocess.run(["pulseaudio", "--check"]).returncode == 0:
                return
            time.sleep(0.1)
        raise RuntimeError("PulseAudio did not start")


class PulseSink:
    """A private virtual speaker for one bot, so parallel meetings don't mix audio."""

    def __init__(self, name: str):
        self.name = name
        self._module: str | None = None

    def __enter__(self) -> "PulseSink":
        ensure_pulseaudio()
        self._module = _pactl("load-module", "module-null-sink", f"sink_name={self.name}",
                              f"sink_properties=device.description={self.name}")
        return self

    def __exit__(self, *exc) -> None:
        if self._module:
            try:
                _pactl("unload-module", self._module)
            except subprocess.CalledProcessError:
                log.warning("could not unload sink %s", self.name)

    @property
    def monitor(self) -> str:
        return f"{self.name}.monitor"


class Recorder:
    def __init__(self, source: str, out: Path):
        self.source, self.out = source, out
        self._proc: subprocess.Popen | None = None
        self.started_at: float = 0.0  # epoch seconds of the first recorded sample (approx.)

    def start(self) -> None:
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self._proc = subprocess.Popen(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "pulse", "-i", self.source,
             "-ac", "1", "-ar", "16000", "-c:a", "flac", str(self.out)],
            stdin=subprocess.DEVNULL)
        self.started_at = time.time()

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.send_signal(signal.SIGINT)  # lets ffmpeg finalize the file
            try:
                self._proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    @property
    def running(self) -> bool:
        return bool(self._proc and self._proc.poll() is None)
