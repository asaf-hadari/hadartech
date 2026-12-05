"""Calibration tool for Meet's page structure.

    python -m meeting_scribe.bot.inspect <meeting-url> [out-dir]

Joins the meeting like the real bot, then every 5 s saves a screenshot and the HTML of every
participant tile. Talk in the meeting from another device and compare the tile HTML of the
speaker with the others: the element/class that appears only while speaking is the value for
MEET_SPEAKING_SELECTOR. Stop with Ctrl+C.
"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from .meet import MeetBot
from .worker import bot_config_from_settings, virtual_display


def main() -> None:
    url, out = sys.argv[1], Path(sys.argv[2] if len(sys.argv) > 2 else "meet-inspect")
    out.mkdir(parents=True, exist_ok=True)
    cfg = bot_config_from_settings()
    cfg.announce_text = ""
    bot = MeetBot(url, out, cfg)
    with virtual_display(), sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            cfg.profile_dir or str(out / "profile"), headless=False,
            executable_path=cfg.chrome_executable or None,
            ignore_default_args=["--enable-automation"],
            args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--lang=en-US"])
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if fail := bot._join(page):
            sys.exit(f"could not join: {fail}")
        print(f"joined – writing snapshots to {out}/")
        i = 0
        try:
            while True:
                i += 1
                page.screenshot(path=str(out / f"{i:04d}.png"))
                tiles = page.locator(cfg.selectors.tile)
                html = "\n\n<!-- ===== tile ===== -->\n".join(
                    tiles.nth(k).evaluate("e => e.outerHTML") for k in range(tiles.count()))
                (out / f"{i:04d}_tiles.html").write_text(html, encoding="utf-8")
                time.sleep(5)
        except KeyboardInterrupt:
            pass
        ctx.close()


if __name__ == "__main__":
    main()
