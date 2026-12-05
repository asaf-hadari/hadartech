"""Google Meet driver (Playwright + real Chrome).

The bot opens the meeting in Chrome (under Xvfb, not headless – Meet rejects headless
browsers), joins with microphone and camera off, records the meeting audio, and polls the
participant tiles to log who is speaking. Everything that depends on Meet's page structure
is in MeetSelectors; Meet changes its markup from time to time, so calibrate it with
`python -m meeting_scribe.bot.inspect <meeting-url>` (see MEETING_SCRIBE.md).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .audio import PulseSink, Recorder

log = logging.getLogger(__name__)


@dataclass
class MeetSelectors:
    name_input: str = 'input[aria-label="Your name"], input[placeholder="Your name"]'
    mic_off: str = '[role="button"][aria-label*="Turn off microphone" i], button[aria-label*="Turn off microphone" i]'
    cam_off: str = '[role="button"][aria-label*="Turn off camera" i], button[aria-label*="Turn off camera" i]'
    join_button: str = r"^(Join now|Ask to join|Join anyway)$"  # regex on the button's accessible name
    dismiss_buttons: str = r"^(Got it|Dismiss|Close)$"
    in_call: str = '[aria-label="Leave call" i], button[aria-label*="Leave call" i]'
    leave_button: str = '[aria-label="Leave call" i], button[aria-label*="Leave call" i]'
    chat_button: str = '[aria-label*="Chat with everyone" i]'
    chat_input: str = 'textarea[aria-label*="Send a message" i]'
    # Participant tiles, their name label, and the "speaking" indicator inside a tile.
    tile: str = "[data-participant-id]"
    tile_name: str = "[data-self-name], span.notranslate"
    speaking: str = ".Oaajhc, .HX2H7, .wEsLMd, .OgVli"
    # Page texts meaning we will not get in / were thrown out (UI forced to English with hl=en).
    failure_texts: tuple[str, ...] = (
        "You can't join this video call", "You can’t join this video call",
        "denied your request", "You've been removed", "You’ve been removed",
        "No one responded to your request", "This meeting has ended", "Invalid video call name")


@dataclass
class BotConfig:
    display_name: str = "מתמלל ישיבות"
    profile_dir: str = ""          # Chrome profile signed into the bot's Google account ("" = guest)
    chrome_executable: str = ""    # e.g. /usr/bin/google-chrome; "" = Playwright's Chromium
    lobby_timeout: float = 600     # max seconds waiting to be admitted
    wait_for_others: float = 900   # max seconds in the call before anyone else joins
    alone_timeout: float = 90      # leave after being alone this long
    max_duration: float = 4 * 3600
    announce_text: str = "שלום, אני בוט התמלול. הישיבה מוקלטת ומתומללת לצורך סיכום."
    poll_ms: int = 250
    selectors: MeetSelectors = field(default_factory=MeetSelectors)


@dataclass
class BotResult:
    ok: bool
    reason: str
    audio_path: str = ""
    speakers_path: str = ""
    participants: list[str] = field(default_factory=list)
    started_at: float = 0.0
    ended_at: float = 0.0


TRACKER_JS = r"""
(cfg) => {
  if (window.__scribe) return;
  const S = window.__scribe = { events: [], last: null, present: [] };
  const clean = s => (s || "").replace(/\s*\((You|את\/ה|אתה|את)\)\s*$/i, "").trim();
  const nameOf = (tile) => {
    for (const el of tile.querySelectorAll(cfg.nameSel)) {
      const t = clean(el.textContent);
      if (t) return t;
    }
    const line = (tile.innerText || "").split("\n").map(clean).find(s => s && s.length < 80);
    return line || tile.getAttribute("data-participant-id");
  };
  const tick = () => {
    const speaking = new Set(), present = new Set();
    for (const tile of document.querySelectorAll(cfg.tileSel)) {
      const n = nameOf(tile);
      if (!n || n === cfg.self) continue;
      present.add(n);
      if (tile.matches(cfg.speakSel) || tile.querySelector(cfg.speakSel)) speaking.add(n);
    }
    const now = [...speaking].sort();
    const key = now.join("\u0001");
    if (key !== S.last) { S.last = key; S.events.push({ t: Date.now() / 1000, speaking: now }); }
    S.present = [...present];
  };
  setInterval(tick, cfg.pollMs);
  tick();
}
"""

DRAIN_JS = "() => { const s = window.__scribe; if (!s) return {events: [], present: []};" \
           " const e = s.events; s.events = []; return {events: e, present: s.present}; }"


def force_english(url: str) -> str:
    """hl=en makes Meet's UI English, so our text-based selectors are stable."""
    u = urlparse(url)
    q = dict(parse_qsl(u.query))
    q["hl"] = "en"
    return urlunparse(u._replace(query=urlencode(q)))


def _copy_profile(src: str) -> str:
    tmp = tempfile.mkdtemp(prefix="scribe-profile-")
    if src and Path(src).exists():
        shutil.copytree(src, tmp, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("Singleton*", "*.lock", "Crashpad", "Cache", "Code Cache"))
    return tmp


class MeetBot:
    def __init__(self, url: str, out_dir: Path, cfg: BotConfig, stop: threading.Event | None = None):
        self.url, self.out, self.cfg = url, Path(out_dir), cfg
        self.stop = stop or threading.Event()
        self.sel = cfg.selectors
        self.events: list[dict] = []
        self.participants: dict[str, None] = {}

    # -- helpers --------------------------------------------------------------------------
    def _click_if_visible(self, page, selector: str, timeout: float = 1500) -> bool:
        try:
            loc = page.locator(selector).first
            loc.wait_for(state="visible", timeout=timeout)
            loc.click()
            return True
        except Exception:  # noqa: BLE001
            return False

    def _failure_text(self, page) -> str | None:
        try:
            text = page.inner_text("body", timeout=2000)
        except Exception:  # noqa: BLE001
            return None
        return next((t for t in self.sel.failure_texts if t in text), None)

    def _drain(self, page) -> list[str]:
        data = page.evaluate(DRAIN_JS)
        self.events.extend(data["events"])
        for name in data["present"]:
            self.participants.setdefault(name, None)
        return data["present"]

    # -- phases ---------------------------------------------------------------------------
    def _join(self, page) -> str | None:
        """Returns None once in the call, or a failure reason."""
        page.goto(force_english(self.url), wait_until="domcontentloaded", timeout=60_000)
        dismiss = re.compile(self.sel.dismiss_buttons, re.I)
        for _ in range(3):
            try:
                page.get_by_role("button", name=dismiss).first.click(timeout=1500)
            except Exception:  # noqa: BLE001
                break
        name_box = page.locator(self.sel.name_input).first
        try:
            name_box.wait_for(state="visible", timeout=4000)
            name_box.fill(self.cfg.display_name)
        except Exception:  # noqa: BLE001
            pass  # signed-in bot: no name box
        self._click_if_visible(page, self.sel.mic_off)
        self._click_if_visible(page, self.sel.cam_off)

        join = page.get_by_role("button", name=re.compile(self.sel.join_button, re.I)).first
        try:
            join.wait_for(state="visible", timeout=30_000)
            join.click()
        except Exception:  # noqa: BLE001
            return self._failure_text(page) or "join button not found"

        deadline = time.time() + self.cfg.lobby_timeout
        while time.time() < deadline and not self.stop.is_set():
            if page.locator(self.sel.in_call).count() > 0:
                return None
            if fail := self._failure_text(page):
                return fail
            time.sleep(1)
        return "cancelled" if self.stop.is_set() else "not admitted (lobby timeout)"

    def _announce(self, page) -> None:
        if not self.cfg.announce_text:
            return
        try:
            if self._click_if_visible(page, self.sel.chat_button, 3000):
                box = page.locator(self.sel.chat_input).first
                box.fill(self.cfg.announce_text, timeout=3000)
                box.press("Enter")
        except Exception:  # noqa: BLE001
            log.info("could not post chat announcement")

    def _in_call_loop(self, page, rec: Recorder) -> str:
        joined = time.time()
        others_seen = False
        alone_since: float | None = None
        while True:
            if self.stop.is_set():
                return "stopped"
            if time.time() - joined > self.cfg.max_duration:
                return "max duration reached"
            if not rec.running:
                return "recorder stopped unexpectedly"
            try:
                present = self._drain(page)
                in_call = page.locator(self.sel.in_call).count() > 0
            except Exception as e:  # noqa: BLE001  page closed / crashed
                return f"browser closed ({e.__class__.__name__})"
            if not in_call:
                return self._failure_text(page) or "call ended"
            if present:
                others_seen, alone_since = True, None
            else:
                alone_since = alone_since or time.time()
                limit = self.cfg.alone_timeout if others_seen else self.cfg.wait_for_others
                if time.time() - alone_since > limit:
                    return "everyone left" if others_seen else "nobody joined"
            time.sleep(1)

    # -- main -----------------------------------------------------------------------------
    def run(self) -> BotResult:
        from playwright.sync_api import sync_playwright

        self.out.mkdir(parents=True, exist_ok=True)
        audio = self.out / "audio.flac"
        sink_name = f"scribe_{uuid.uuid4().hex[:8]}"
        profile = _copy_profile(self.cfg.profile_dir)
        result = BotResult(ok=False, reason="")
        rec = None
        try:
            with PulseSink(sink_name) as sink, sync_playwright() as pw:
                args = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                        "--autoplay-policy=no-user-gesture-required", "--no-first-run",
                        "--no-default-browser-check", "--disable-blink-features=AutomationControlled",
                        "--lang=en-US", "--window-size=1280,800"]
                if hasattr(os, "geteuid") and os.geteuid() == 0:
                    args.append("--no-sandbox")
                ctx = pw.chromium.launch_persistent_context(
                    profile, headless=False, args=args,
                    executable_path=self.cfg.chrome_executable or None,
                    ignore_default_args=["--enable-automation", "--mute-audio"],
                    env={**os.environ, "PULSE_SINK": sink.name},
                    viewport={"width": 1280, "height": 800},
                    permissions=["microphone", "camera"])
                try:
                    page = ctx.pages[0] if ctx.pages else ctx.new_page()
                    if fail := self._join(page):
                        result.reason = fail
                        return result
                    rec = Recorder(sink.monitor, audio)
                    rec.start()
                    result.started_at = rec.started_at
                    page.evaluate(TRACKER_JS, {
                        "tileSel": self.sel.tile, "nameSel": self.sel.tile_name, "speakSel": self.sel.speaking,
                        "self": self.cfg.display_name, "pollMs": self.cfg.poll_ms})
                    self._announce(page)
                    result.reason = self._in_call_loop(page, rec)
                    result.ok = True
                    try:
                        self._drain(page)
                        self._click_if_visible(page, self.sel.leave_button, 2000)
                    except Exception:  # noqa: BLE001
                        pass
                finally:
                    if rec:
                        rec.stop()
                    ctx.close()
        except Exception as e:  # noqa: BLE001
            log.exception("bot crashed")
            result.reason = result.reason or f"bot error: {e}"
            result.ok = bool(rec and audio.exists() and audio.stat().st_size > 0)
        finally:
            shutil.rmtree(profile, ignore_errors=True)

        result.ended_at = time.time()
        if result.ok:
            speakers = [{"t": round(e["t"] - result.started_at, 3), "speaking": e["speaking"]}
                        for e in self.events]
            sp = self.out / "speakers.json"
            sp.write_text(json.dumps(speakers, ensure_ascii=False, indent=1), encoding="utf-8")
            result.audio_path, result.speakers_path = str(audio), str(sp)
            result.participants = list(self.participants)
        (self.out / "result.json").write_text(json.dumps(asdict(result), ensure_ascii=False, indent=1),
                                              encoding="utf-8")
        return result
