import base64
import hashlib
import hmac
import json
import time
import zipfile
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from meeting_scribe import db
from meeting_scribe.config import Settings
from meeting_scribe.main import create_app
from meeting_scribe.pipeline import Pipeline
from meeting_scribe.recall import verify_webhook
from meeting_scribe.storage.local import LocalStorage
from meeting_scribe.storage import StorageError
from meeting_scribe.transcript import parse_transcript

RAW = [
    {"participant": {"id": 1, "name": "דנה כהן"}, "words": [
        {"text": "שלום", "start_timestamp": {"relative": 0.5}, "end_timestamp": {"relative": 1.0}},
        {"text": "לכולם.", "start_timestamp": {"relative": 1.0}, "end_timestamp": {"relative": 1.6}}]},
    {"participant": {"id": 1, "name": "דנה כהן"}, "words": [
        {"text": "נתחיל", "start_timestamp": {"relative": 2.0}, "end_timestamp": {"relative": 2.5}}]},
    {"participant": {"id": 2, "name": "יוסי לוי"}, "words": [
        {"text": "אני", "start_timestamp": {"relative": 4.0}, "end_timestamp": {"relative": 4.3}},
        {"text": "אכין", "start_timestamp": {"relative": 4.3}, "end_timestamp": {"relative": 4.8}},
        {"text": "מצגת", "start_timestamp": {"relative": 4.8}, "end_timestamp": {"relative": 5.2}}]},
    {"participant": {"id": 3, "name": ""}, "words": [
        {"text": "מעולה", "start_timestamp": {"relative": 7.0}, "end_timestamp": {"relative": 7.4}}]},
]

SUMMARY = {
    "title": "ישיבת צוות", "executive_summary": "דיון קצר.",
    "topics": [{"topic": "מצגת", "summary": "יוסי יכין מצגת."}],
    "decisions": ["להכין מצגת"],
    "action_items": [{"task": "הכנת מצגת", "owner": "יוסי לוי", "due": "יום ה'", "notes": ""}],
    "open_questions": [], "next_steps": "",
}


class FakeRecall:
    def __init__(self):
        self.bots, self.created_transcripts = {}, []
        self.transcript_status = "processing"

    def create_bot(self, meeting_url, *, bot_name, join_at, metadata):
        bid = f"bot-{len(self.bots) + 1}"
        self.bots[bid] = {"id": bid, "status_changes": [{"code": "ready"}], "recordings": [{"id": "rec-1"}]}
        return {"id": bid}

    def get_bot(self, bot_id):
        return self.bots[bot_id]

    def create_transcript(self, recording_id, language_code):
        self.created_transcripts.append((recording_id, language_code))
        return {"id": "tr-1"}

    def get_transcript(self, tid):
        return {"id": tid, "status": {"code": self.transcript_status}, "data": {"download_url": "https://x"}}

    def download_transcript(self, t):
        return RAW

    def delete_bot(self, bot_id):
        self.bots[bot_id]["deleted"] = True

    def leave_call(self, bot_id):
        pass


class FakeSummarizer:
    def __init__(self):
        self.calls = []

    def summarize(self, text, **kw):
        self.calls.append((text, kw))
        return SUMMARY


class FakeMailer:
    def __init__(self):
        self.sent = []

    def send(self, to, subject, text, body_html, attachments=()):
        self.sent.append({"to": to, "subject": subject, "text": text, "html": body_html, "attachments": attachments})


@pytest.fixture
def env(tmp_path):
    secret = "whsec_" + base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()
    s = Settings(_env_file=None, database_path=":memory:", recall_webhook_secret=secret,
                 allowed_email_domains="org.co.il", local_storage_root=str(tmp_path / "out"))
    p = Pipeline(settings=s, store=db.JobStore(":memory:"), recall=FakeRecall(), summarizer=FakeSummarizer(),
                 storage=LocalStorage(s.local_storage_root), mailer=FakeMailer())
    app = create_app(pipeline=p, settings=s, start_poller=False)
    with TestClient(app) as client:
        yield client, p, secret, tmp_path


def signed_post(client, secret, payload):
    body = json.dumps(payload).encode()
    mid, ts = "msg_1", str(int(time.time()))
    key = base64.b64decode(secret.removeprefix("whsec_"))
    sig = base64.b64encode(hmac.new(key, f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return client.post("/webhooks/recall", content=body, headers={
        "webhook-id": mid, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}",
        "content-type": "application/json"})


def new_job(client, **over):
    data = {"meeting_url": "https://teams.microsoft.com/l/meetup-join/abc", "title": "צוות",
            "requester_email": "dana@org.co.il", "requester_name": "דנה", "folder": "הנהלה/2026"}
    data.update(over)
    return client.post("/api/jobs", json=data)


def test_parse_merges_same_speaker_and_names_unknown():
    turns = parse_transcript(RAW)
    assert [t.speaker for t in turns] == ["דנה כהן", "יוסי לוי", "דובר 1"]
    assert turns[0].text == "שלום לכולם. נתחיל"


def test_full_flow_via_webhooks(env):
    client, p, secret, tmp = env
    r = new_job(client)
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["status"] == "scheduled"

    assert signed_post(client, secret, {"event": "bot.in_call_recording",
                                        "data": {"data": {"code": "in_call_recording"}, "bot": {"id": "bot-1"}}}).status_code == 200
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "in_call"

    signed_post(client, secret, {"event": "bot.done", "data": {"data": {"code": "done"}, "bot": {"id": "bot-1"}}})
    assert p.recall.created_transcripts == [("rec-1", "he")]
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "transcribing"

    signed_post(client, secret, {"event": "transcript.done", "data": {"transcript": {"id": "tr-1"}}})
    final = client.get(f"/api/jobs/{job['id']}").json()
    assert final["status"] == "completed", final["error"]
    assert final["summary"]["action_items"][0]["owner"] == "יוסי לוי"

    folder = tmp / "out" / "הנהלה" / "2026"
    names = sorted(f.name for f in folder.iterdir())
    assert len(names) == 4 and any(n.endswith("_סיכום.docx") for n in names)
    # Word document contains the speaker names, right-to-left
    docx = next(folder.glob("*_תמלול.docx")).read_bytes()
    xml = zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml").decode()
    assert "יוסי לוי" in xml and "<w:bidi/>" in xml

    mail = p.mailer.sent[-1]
    assert mail["to"] == "dana@org.co.il"
    assert final["folder_link"] in mail["html"] and "הכנת מצגת" in mail["html"]
    assert mail["attachments"][0].name.endswith("_סיכום.docx")

    # duplicate webhook does not re-process
    signed_post(client, secret, {"event": "transcript.done", "data": {"transcript": {"id": "tr-1"}}})
    assert len(p.summarizer.calls) == 1


def test_polling_fallback(env):
    client, p, *_ = env
    job = new_job(client).json()
    p.recall.bots["bot-1"]["status_changes"].append({"code": "done"})
    p.poll_once()
    assert p.store.get(job["id"])["status"] == "transcribing"
    p.poll_once()  # transcript still processing
    assert p.store.get(job["id"])["status"] == "transcribing"
    p.recall.transcript_status = "done"
    p.poll_once()
    assert p.store.get(job["id"])["status"] == "completed"


def test_fatal_bot_emails_failure(env):
    client, p, secret, _ = env
    job = new_job(client).json()
    signed_post(client, secret, {"event": "bot.fatal",
                                 "data": {"data": {"code": "fatal", "sub_code": "meeting_not_found"}, "bot": {"id": "bot-1"}}})
    j = client.get(f"/api/jobs/{job['id']}").json()
    assert j["status"] == "failed" and "meeting_not_found" in j["error"]
    assert "נכשל" in p.mailer.sent[-1]["subject"]


def test_rejects_bad_signature(env):
    client, *_ = env
    r = client.post("/webhooks/recall", json={"event": "bot.done"},
                    headers={"webhook-id": "x", "webhook-timestamp": str(int(time.time())), "webhook-signature": "v1,AAAA"})
    assert r.status_code == 401


def test_validation(env):
    client, *_ = env
    assert new_job(client, meeting_url="https://evil.example.com/x").status_code == 422
    assert new_job(client, requester_email="a@gmail.com").status_code == 403
    assert new_job(client, folder="../../etc").status_code == 422


def test_cancel_scheduled(env):
    client, p, *_ = env
    job = new_job(client).json()
    r = client.post(f"/api/jobs/{job['id']}/cancel")
    assert r.json()["status"] == "failed" and p.recall.bots["bot-1"]["deleted"]


def test_local_storage_link_base(tmp_path):
    s = LocalStorage(str(tmp_path), "\\\\fileserver\\meetings")
    from meeting_scribe.documents import OutputFile
    link = s.save("a/b", [OutputFile("x.txt", b"hi", "text/plain")])
    assert link == "\\\\fileserver\\meetings\\a\\b"
    with pytest.raises(StorageError):
        s.validate_folder("a/../../b")


def test_verify_webhook_rejects_old_timestamp():
    secret = "whsec_" + base64.b64encode(b"k" * 32).decode()
    assert not verify_webhook(secret, {"webhook-id": "1", "webhook-timestamp": "1000", "webhook-signature": "v1,x"}, b"{}")
