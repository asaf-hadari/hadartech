import io
import json
import zipfile
from concurrent.futures import Future
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from meeting_scribe import db
from meeting_scribe.asr import Word
from meeting_scribe.config import Settings
from meeting_scribe.main import create_app
from meeting_scribe.pipeline import Pipeline
from meeting_scribe.providers import ModelRegistry
from meeting_scribe.storage import StorageError
from meeting_scribe.storage.local import LocalStorage
from meeting_scribe.transcript import parse_transcript

MEET = "https://meet.google.com/abc-defg-hij"

WORDS = [Word(0.5, 1.0, "שלום"), Word(1.0, 1.6, "לכולם."), Word(2.0, 2.5, "נתחיל"),
         Word(4.0, 4.3, "אני"), Word(4.3, 4.8, "אכין"), Word(4.8, 5.2, "מצגת")]
EVENTS = [{"t": 0.4, "speaking": ["דנה כהן"]}, {"t": 2.8, "speaking": []},
          {"t": 3.9, "speaking": ["יוסי לוי"]}, {"t": 5.5, "speaking": []}]

SUMMARY = {
    "title": "ישיבת צוות", "executive_summary": "דיון קצר.",
    "topics": [{"topic": "מצגת", "summary": "יוסי יכין מצגת."}],
    "decisions": ["להכין מצגת"],
    "action_items": [{"task": "הכנת מצגת", "owner": "יוסי לוי", "due": "יום ה'", "notes": ""}],
    "open_questions": [], "next_steps": "",
}


class FakeLauncher:
    """Simulates bot processes: the test decides when a bot 'finishes' and with what result."""

    def __init__(self, root):
        self.root = Path(root)
        self.started, self.results, self.stopped = [], {}, []

    def out_dir(self, job_id):
        return self.root / job_id

    def start(self, job_id, url):
        self.started.append((job_id, url))
        self.out_dir(job_id).mkdir(parents=True, exist_ok=True)

    def is_running(self, job_id):
        return any(j == job_id for j, _ in self.started) and job_id not in self.results

    def running_count(self, ids):
        return sum(self.is_running(j) for j in ids)

    def result(self, job_id):
        return self.results.get(job_id)

    def stop(self, job_id):
        self.stopped.append(job_id)

    def finish(self, job_id, ok=True, reason="everyone left", events=EVENTS):
        out = self.out_dir(job_id)
        (out / "audio.flac").write_bytes(b"fLaC")
        (out / "speakers.json").write_text(json.dumps(events, ensure_ascii=False))
        self.results[job_id] = {"ok": ok, "reason": reason}


class FakeTranscriber:
    def __init__(self):
        self.calls = []

    def transcribe(self, path, language):
        self.calls.append((path, language))
        return WORDS


class FakeJsonModel:
    def __init__(self):
        self.calls = []

    def generate_json(self, system, user, schema):
        self.calls.append((system, user, schema))
        return SUMMARY


class FakeMailer:
    def __init__(self):
        self.sent = []

    def send(self, to, subject, text, body_html, attachments=()):
        self.sent.append({"to": to, "subject": subject, "text": text, "html": body_html, "attachments": attachments})


class InlineExecutor:
    def submit(self, fn, *a):
        f = Future()
        f.set_result(fn(*a))
        return f


@pytest.fixture
def env(tmp_path):
    s = Settings(_env_file=None, database_path=":memory:", allowed_email_domains="org.co.il",
                 local_storage_root=str(tmp_path / "out"), max_concurrent_bots=1)
    transcriber, summary_model = FakeTranscriber(), FakeJsonModel()
    models = ModelRegistry(s, summary_factory=lambda spec, _: summary_model,
                           transcriber_factory=lambda spec, _: transcriber)
    p = Pipeline(settings=s, store=db.JobStore(":memory:"), launcher=FakeLauncher(tmp_path / "rec"),
                 models=models, storage=LocalStorage(s.local_storage_root), mailer=FakeMailer(),
                 executor=InlineExecutor())
    p.fake_transcriber, p.fake_summary_model = transcriber, summary_model
    app = create_app(pipeline=p, settings=s, start_poller=False)
    with TestClient(app) as client:
        yield client, p, tmp_path


def new_job(client, **over):
    data = {"meeting_url": MEET, "title": "צוות", "requester_email": "dana@org.co.il",
            "requester_name": "דנה", "folder": "הנהלה/2026"}
    data.update(over)
    return client.post("/api/jobs", json=data)


def test_full_flow(env):
    client, p, tmp = env
    r = new_job(client)
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["status"] == "scheduled"

    p.tick()
    assert p.launcher.started == [(job["id"], MEET)]
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "in_call"
    p.tick()  # still running – nothing changes
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "in_call"

    p.launcher.finish(job["id"])
    p.tick()
    final = client.get(f"/api/jobs/{job['id']}").json()
    assert final["status"] == "completed", final["error"]
    assert p.fake_transcriber.calls[0][1] == "he"
    # the transcript sent to the summary model is split by speaker using the bot's speaking timeline
    text = p.fake_summary_model.calls[0][1]
    assert "דנה כהן: שלום לכולם. נתחיל" in text and "יוסי לוי: אני אכין מצגת" in text

    folder = tmp / "out" / "הנהלה" / "2026"
    assert len(list(folder.iterdir())) == 4
    docx = next(folder.glob("*_תמלול.docx")).read_bytes()
    xml = zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml").decode()
    assert "יוסי לוי" in xml and "<w:bidi/>" in xml

    mail = p.mailer.sent[-1]
    assert mail["to"] == "dana@org.co.il" and final["folder_link"] in mail["html"]
    assert not p.launcher.out_dir(job["id"]).exists()  # recording deleted (KEEP_AUDIO=false)


def test_scheduled_in_future_and_concurrency_limit(env):
    client, p, _ = env
    later = new_job(client, join_at="2099-01-01T10:00:00Z").json()
    a = new_job(client, meeting_url="https://meet.google.com/aaa-aaaa-aaa").json()
    b = new_job(client, meeting_url="https://meet.google.com/bbb-bbbb-bbb").json()
    assert "עלול להצטרף באיחור" in b["notice"]  # capacity (1 bot) already taken at this time
    p.tick()
    assert [j for j, _ in p.launcher.started] == [a["id"]]  # limit 1, future job not started
    p.launcher.finish(a["id"])
    p.tick()
    assert [j for j, _ in p.launcher.started] == [a["id"], b["id"]]
    assert "notice" not in later or not later["notice"]
    assert p.store.get(later["id"])["status"] == "scheduled"


@pytest.mark.parametrize("reason,expected", [
    ("not admitted (lobby timeout)", "לא הוכנס"),
    ("You can't join this video call", "חסם"),
])
def test_join_failures_email_requester(env, reason, expected):
    client, p, _ = env
    job = new_job(client).json()
    p.tick()
    p.launcher.results[job["id"]] = {"ok": False, "reason": reason}
    p.tick()
    j = client.get(f"/api/jobs/{job['id']}").json()
    assert j["status"] == "failed" and expected in j["error"]
    assert "נכשל" in p.mailer.sent[-1]["subject"]


def test_nobody_joined(env):
    client, p, _ = env
    job = new_job(client).json()
    p.tick()
    p.launcher.finish(job["id"], reason="nobody joined", events=[])
    p.tick()
    assert "אף משתתף" in p.store.get(job["id"])["error"]


def test_cancel(env):
    client, p, _ = env
    sched = new_job(client, join_at="2099-01-01T10:00:00Z").json()
    assert client.post(f"/api/jobs/{sched['id']}/cancel").json()["status"] == "failed"
    live = new_job(client).json()
    p.tick()
    client.post(f"/api/jobs/{live['id']}/cancel")
    assert p.launcher.stopped == [live["id"]]  # bot asked to leave; recording still processed


def test_validation(env):
    client, *_ = env
    assert new_job(client, meeting_url="https://zoom.us/j/123").status_code == 422
    assert new_job(client, meeting_url="https://meet.google.com.evil.com/abc-defg-hij").status_code == 422
    assert new_job(client, requester_email="a@gmail.com").status_code == 403
    assert new_job(client, folder="../../etc").status_code == 422


def test_parse_names_unknown_speakers():
    segs = [{"participant": {"id": 3, "name": ""}, "words": [
        {"text": "מעולה", "start_timestamp": {"relative": 7.0}, "end_timestamp": {"relative": 7.4}}]}]
    assert parse_transcript(segs)[0].speaker == "דובר 1"


def test_local_storage_link_base(tmp_path):
    from meeting_scribe.documents import OutputFile
    s = LocalStorage(str(tmp_path), "\\\\fileserver\\meetings")
    assert s.save("a/b", [OutputFile("x.txt", b"hi", "text/plain")]) == "\\\\fileserver\\meetings\\a\\b"
    with pytest.raises(StorageError):
        s.validate_folder("a/../../b")


def test_same_meeting_ordered_by_several_people_gets_one_bot(env):
    client, p, tmp = env
    first = new_job(client, join_at="2099-01-01T10:00:00Z").json()
    # Yossi orders the same meeting (other link form, slightly earlier, own folder and model choice)
    second = new_job(client, meeting_url=MEET.upper().replace("HTTPS://MEET.GOOGLE.COM", "https://meet.google.com") + "?authuser=1",
                     requester_email="yossi@org.co.il", requester_name="יוסי", folder="פיתוח",
                     join_at="2099-01-01T09:55:00Z").json()
    assert second["merged"] and second["id"] == first["id"]
    assert [x["email"] for x in second["subscribers"]] == ["dana@org.co.il", "yossi@org.co.il"]
    assert second["join_at"].startswith("2099-01-01T09:55")  # earliest requested time wins
    # Dana orders again -> no duplicate subscriber
    assert len(new_job(client, join_at="2099-01-01T10:00:00Z").json()["subscribers"]) == 2
    # Same link next week = a different meeting (recurring links)
    assert not new_job(client, join_at="2099-01-08T10:00:00Z").json()["merged"]

    p.store.update(first["id"], join_at=None)
    p.tick()
    assert len(p.launcher.started) == 1  # one bot only
    p.launcher.finish(first["id"])
    p.tick()
    job = client.get(f"/api/jobs/{first['id']}").json()
    assert job["status"] == "completed"
    assert len(p.fake_summary_model.calls) == 1  # one summary
    # files in both requested folders, one email each with its own folder link
    assert len(list((tmp / "out" / "הנהלה" / "2026").iterdir())) == 4
    assert len(list((tmp / "out" / "פיתוח").iterdir())) == 4
    mails = {m["to"]: m for m in p.mailer.sent}
    assert set(mails) == {"dana@org.co.il", "yossi@org.co.il"}
    links = {x["email"]: x["folder_link"] for x in p.store.subscribers(first["id"])}
    assert links["dana@org.co.il"] != links["yossi@org.co.il"]
    for email, mail in mails.items():
        assert links[email] in mail["html"]  # each person gets the link to the folder they chose


def test_subscriber_cancel_only_removes_them(env):
    client, p, _ = env
    job = new_job(client).json()
    new_job(client, requester_email="yossi@org.co.il")
    r = client.post(f"/api/jobs/{job['id']}/cancel", json={"email": "yossi@org.co.il"}).json()
    assert r["result"] == "unsubscribed" and r["status"] == "scheduled"
    assert [x["email"] for x in r["subscribers"]] == ["dana@org.co.il"]
    r = client.post(f"/api/jobs/{job['id']}/cancel", json={"email": "dana@org.co.il"}).json()
    assert r["result"] == "cancelled" and r["status"] == "failed"  # last one -> bot cancelled


def test_failure_emails_every_subscriber(env):
    client, p, _ = env
    job = new_job(client).json()
    new_job(client, requester_email="yossi@org.co.il")
    p.tick()
    p.launcher.results[job["id"]] = {"ok": False, "reason": "not admitted (lobby timeout)"}
    p.tick()
    assert {m["to"] for m in p.mailer.sent} == {"dana@org.co.il", "yossi@org.co.il"}


def test_email_date_reads_right_to_left():
    from meeting_scribe.mailer import render_email
    subject, _, body = render_email({"title": "ישיבה"}, {"title": "השקה"}, "https://x", ["דנה"], "2026-12-07", "he")
    assert subject == "סיכום ישיבה: השקה, 07.12.2026"
    assert '<span dir="ltr" style="white-space:nowrap">07.12.2026</span>' in body
