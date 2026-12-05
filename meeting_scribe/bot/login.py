"""One-time setup: sign the bot's Google account into a Chrome profile.

Run on a machine with a screen (or over VNC):
    python -m meeting_scribe.bot.login /srv/scribe/bot-profile
Sign in to the bot's Google Workspace account, then close the browser window.
Set BOT_PROFILE_DIR to that folder. Each meeting gets a temporary copy of the profile.
"""
import sys

from playwright.sync_api import sync_playwright

from ..config import get_settings


def main() -> None:
    profile = sys.argv[1] if len(sys.argv) > 1 else get_settings().bot_profile_dir
    if not profile:
        sys.exit("usage: python -m meeting_scribe.bot.login <profile-dir>")
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            profile, headless=False, executable_path=get_settings().chrome_executable or None,
            ignore_default_args=["--enable-automation"], args=["--disable-blink-features=AutomationControlled"])
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://accounts.google.com/")
        print("Sign in, then close the browser window.")
        page.wait_for_event("close", timeout=0)
        ctx.close()
    print(f"Saved profile to {profile}")


if __name__ == "__main__":
    main()
