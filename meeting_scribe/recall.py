"""Recall.ai client – the service that sends the bot into Zoom / Teams / Google Meet / Webex.

Recall handles joining the meeting from a link, recording, and attributing speech to
participants (it uses the meeting platform's own active-speaker data, so speakers get
their real display names). All Recall-specific request/response shapes live in this
module so they are easy to adjust if the API changes.

Flow used by the app:
  1. create_bot()           -> bot joins at join_at (or immediately)
  2. webhook bot.done       -> recording is ready
  3. create_transcript()    -> asynchronous, high-accuracy transcription (Hebrew supported)
  4. webhook transcript.done-> download_transcript()
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any

import httpx


class RecallError(RuntimeError):
    pass


class RecallClient:
    def __init__(self, api_key: str, base_url: str, *, http: httpx.Client | None = None):
        self._http = http or httpx.Client(timeout=60)
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Token {api_key}", "Accept": "application/json"}

    def _req(self, method: str, path: str, **kw) -> Any:
        r = self._http.request(method, f"{self._base}{path}", headers=self._headers, **kw)
        if r.status_code >= 400:
            raise RecallError(f"Recall {method} {path} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.content else None

    # -- bots ----------------------------------------------------------------
    def create_bot(self, meeting_url: str, *, bot_name: str, join_at: str | None,
                   metadata: dict[str, str]) -> dict:
        body: dict[str, Any] = {
            "meeting_url": meeting_url,
            "bot_name": bot_name,
            "metadata": metadata,
            # No real-time transcript: we run async transcription after the call,
            # which is more accurate (and supports Hebrew).
        }
        if join_at:
            body["join_at"] = join_at
        return self._req("POST", "/bot/", json=body)

    def get_bot(self, bot_id: str) -> dict:
        return self._req("GET", f"/bot/{bot_id}/")

    def leave_call(self, bot_id: str) -> None:
        self._req("POST", f"/bot/{bot_id}/leave_call/")

    def delete_bot(self, bot_id: str) -> None:
        """Cancel a scheduled bot that has not joined yet."""
        self._req("DELETE", f"/bot/{bot_id}/")

    # -- transcripts -------------------------------------------------------------
    def create_transcript(self, recording_id: str, language_code: str) -> dict:
        body = {"provider": {"recallai_async": {"language_code": language_code}}}
        return self._req("POST", f"/recording/{recording_id}/create_transcript/", json=body)

    def get_transcript(self, transcript_id: str) -> dict:
        return self._req("GET", f"/transcript/{transcript_id}/")

    def download_transcript(self, transcript: dict) -> list[dict]:
        url = (transcript.get("data") or {}).get("download_url")
        if not url:
            raise RecallError(f"Transcript {transcript.get('id')} has no download_url yet")
        r = self._http.get(url)  # pre-signed URL, no auth header
        r.raise_for_status()
        return r.json()


# -- helpers that read Recall objects ---------------------------------------------

def bot_status(bot: dict) -> str:
    """Latest status code, e.g. joining_call, in_call_recording, call_ended, done, fatal."""
    changes = bot.get("status_changes") or []
    return changes[-1]["code"] if changes else (bot.get("status") or {}).get("code", "")


def bot_recording_id(bot: dict) -> str | None:
    recs = bot.get("recordings") or []
    return recs[0]["id"] if recs else None


def verify_webhook(secret: str, headers: dict[str, str], body: bytes, tolerance: int = 300) -> bool:
    """Verify a Svix-signed webhook (Recall delivers webhooks through Svix).

    Signed content is "{webhook-id}.{webhook-timestamp}.{body}", HMAC-SHA256 with the
    base64 secret that follows the "whsec_" prefix. The header holds space-separated
    "v1,<base64 signature>" entries.
    """
    h = {k.lower(): v for k, v in headers.items()}
    msg_id = h.get("webhook-id") or h.get("svix-id")
    ts = h.get("webhook-timestamp") or h.get("svix-timestamp")
    sigs = h.get("webhook-signature") or h.get("svix-signature")
    if not (msg_id and ts and sigs):
        return False
    try:
        if abs(time.time() - int(ts)) > tolerance:
            return False
    except ValueError:
        return False
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signed = f"{msg_id}.{ts}.".encode() + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for part in sigs.split():
        version, _, sig = part.partition(",")
        if version == "v1" and hmac.compare_digest(sig, expected):
            return True
    return False
