"""Personal (free) Google account: e-mail allow-list and one-time OAuth consent."""
import json
import os

import httpx
import pytest

from meeting_scribe import google_connect
from meeting_scribe.config import Settings
from meeting_scribe.google_auth import GoogleUserCredentials, USER_SCOPES, google_credentials


def test_email_allowed():
    open_ = Settings(_env_file=None)
    assert open_.email_allowed("anyone@gmail.com")
    s = Settings(_env_file=None, allowed_email_domains="corp.co.il", allowed_emails="Tester@Gmail.com")
    assert s.email_allowed("tester@gmail.com", None, check_hd=True)
    assert not s.email_allowed("other@gmail.com")
    assert s.email_allowed("a@corp.co.il", "corp.co.il", check_hd=True)
    assert not s.email_allowed("a@corp.co.il", None, check_hd=True)  # consumer account on the org domain
    only_list = Settings(_env_file=None, allowed_emails="me@gmail.com")
    assert only_list.email_allowed("me@gmail.com") and not only_list.email_allowed("x@gmail.com")


def _token_server(scope: str):
    def handler(request: httpx.Request):
        body = dict(x.split("=", 1) for x in request.content.decode().split("&"))
        assert body["grant_type"] == "authorization_code" and body["code"] == "abc"
        return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt", "scope": scope})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_connect_flow_saves_token(tmp_path):
    url = google_connect.auth_url("cid", "http://localhost:8765/", "st")
    assert "access_type=offline" in url and "prompt=consent" in url and "gmail.send" in url
    assert google_connect._code_from("state=st&code=abc", "st") == "abc"
    with pytest.raises(SystemExit):
        google_connect._code_from("state=other&code=abc", "st")

    info = google_connect.exchange("abc", "cid", "sec", "http://localhost:8765/",
                                   http=_token_server(" ".join(USER_SCOPES)))
    out = tmp_path / "secrets" / "tok.json"
    google_connect.save(info, str(out))
    assert json.loads(out.read_text())["refresh_token"] == "rt"
    assert oct(os.stat(out).st_mode & 0o777) == "0o600"

    s = Settings(_env_file=None, google_user_token_file=str(out))
    assert isinstance(google_credentials(s, USER_SCOPES), GoogleUserCredentials)


def test_connect_requires_all_scopes():
    with pytest.raises(SystemExit):
        google_connect.exchange("abc", "cid", "sec", "http://localhost:8765/",
                                http=_token_server(USER_SCOPES[0]))


def test_not_connected_error():
    with pytest.raises(RuntimeError):
        google_credentials(Settings(_env_file=None), USER_SCOPES)
