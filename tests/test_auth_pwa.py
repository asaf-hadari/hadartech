"""Sign in with Google (org domain only) and installable-app files."""
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from meeting_scribe import db
from meeting_scribe.auth import make_router
from meeting_scribe.config import Settings
from meeting_scribe.main import create_app
from meeting_scribe.pipeline import Pipeline
from meeting_scribe.providers import ModelRegistry
from meeting_scribe.storage.local import LocalStorage
from tests.test_flow import MEET, FakeLauncher, FakeMailer, InlineExecutor

CLAIMS = {
    "dana@org.co.il": {"email": "dana@org.co.il", "email_verified": True, "hd": "org.co.il", "name": "דנה כהן"},
    "yossi@org.co.il": {"email": "yossi@org.co.il", "email_verified": True, "hd": "org.co.il", "name": "יוסי"},
    "x@gmail.com": {"email": "x@gmail.com", "email_verified": True, "name": "X"},
}


def google_token_endpoint(req: httpx.Request) -> httpx.Response:
    form = parse_qs(req.content.decode())
    assert form["client_id"] == ["cid"] and form["client_secret"] == ["secret"]
    assert form["redirect_uri"] == ["https://scribe.org.co.il/auth/callback"]
    return httpx.Response(200, json={"id_token": form["code"][0]})  # test: code == which user


@pytest.fixture
def client(tmp_path):
    s = Settings(_env_file=None, database_path=":memory:", allowed_email_domains="org.co.il",
                 local_storage_root=str(tmp_path), google_oauth_client_id="cid",
                 google_oauth_client_secret="secret", session_secret="s3cr3t",
                 public_base_url="https://scribe.org.co.il")
    p = Pipeline(settings=s, store=db.JobStore(":memory:"), launcher=FakeLauncher(tmp_path / "rec"),
                 models=ModelRegistry(s, summary_factory=lambda *a: None, transcriber_factory=lambda *a: None),
                 storage=LocalStorage(str(tmp_path)), mailer=FakeMailer(), executor=InlineExecutor())
    router = make_router(s, http=httpx.Client(transport=httpx.MockTransport(google_token_endpoint)),
                         verify_id_token=lambda token: CLAIMS[token])
    app = create_app(pipeline=p, settings=s, start_poller=False, auth_router=router)
    with TestClient(app, base_url="https://scribe.org.co.il") as c:
        yield c


def sign_in(c, email):
    r = c.get("/auth/login", follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    return c.get("/auth/callback", params={"code": email, "state": q["state"][0]}, follow_redirects=False)


def test_requires_login_and_redirects_to_google_with_org_domain(client):
    assert client.get("/", follow_redirects=False).headers["location"] == "/auth/login"
    assert client.get("/api/jobs").status_code == 401
    loc = client.get("/auth/login", follow_redirects=False).headers["location"]
    assert loc.startswith("https://accounts.google.com/o/oauth2/v2/auth")
    q = parse_qs(urlparse(loc).query)
    assert q["hd"] == ["org.co.il"] and q["scope"] == ["openid email profile"]


def test_state_is_checked(client):
    client.get("/auth/login", follow_redirects=False)
    assert client.get("/auth/callback", params={"code": "dana@org.co.il", "state": "forged"}).status_code == 400


def test_only_org_accounts(client):
    assert sign_in(client, "x@gmail.com").status_code == 403
    assert client.get("/api/jobs").status_code == 401


def test_signed_in_user_is_the_requester_and_sees_only_own_orders(client):
    assert sign_in(client, "dana@org.co.il").status_code == 303
    assert client.get("/api/me").json()["user"] == {"email": "dana@org.co.il", "name": "דנה כהן"}
    # the form's e-mail field is ignored: the order is in the signed-in user's name
    job = client.post("/api/jobs", json={"meeting_url": MEET, "folder": "a",
                                         "requester_email": "ceo@org.co.il"}).json()
    assert job["requester_email"] == "dana@org.co.il" and job["requester_name"] == "דנה כהן"
    assert len(client.get("/api/jobs").json()) == 1

    client.get("/auth/logout")
    sign_in(client, "yossi@org.co.il")
    assert client.get("/api/jobs").json() == []                       # not Dana's orders
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 404


def test_pwa_files_are_public(client):
    m = client.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.json()["display"] == "standalone" and m.json()["dir"] == "rtl"
    for icon in m.json()["icons"]:
        assert client.get(icon["src"]).headers["content-type"] == "image/png"
    assert "serviceWorker" not in client.get("/sw.js").text and client.get("/sw.js").status_code == 200
    assert client.get("/static/apple-touch-icon.png").status_code == 200
