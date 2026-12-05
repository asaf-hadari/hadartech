import base64
import email
import json

import httpx
import pytest

from meeting_scribe.config import Settings
from meeting_scribe.documents import OutputFile
from meeting_scribe.mailer import Mailer
from meeting_scribe.storage import StorageError
from meeting_scribe.storage.gdrive import GoogleDriveStorage, GDOC

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
FOLDER_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz"


class FakeCreds:
    def headers(self):
        return {"Authorization": "Bearer t"}


class FakeDrive:
    """Minimal in-memory Drive API behind httpx.MockTransport."""

    def __init__(self, can_add=True):
        self.folders = {FOLDER_ID: ("root-or-shared", None), "ROOT": ("root", None)}
        self.uploads, self.permissions, self.can_add = [], [], can_add

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path, params = req.url.path, dict(req.url.params)
        if req.method == "GET" and path.startswith("/drive/v3/files/"):
            fid = path.rsplit("/", 1)[1]
            if fid not in self.folders:
                return httpx.Response(404, json={})
            return httpx.Response(200, json={"id": fid, "mimeType": "application/vnd.google-apps.folder",
                                             "capabilities": {"canAddChildren": self.can_add}})
        if req.method == "GET" and path == "/drive/v3/files":
            q = params["q"]
            hits = [fid for fid, (name, parent) in self.folders.items() if f"name = '{name}'" in q and f"'{parent}'" in q]
            return httpx.Response(200, json={"files": [{"id": h} for h in hits]})
        if req.method == "POST" and path == "/drive/v3/files":
            body = json.loads(req.content)
            fid = f"F{len(self.folders)}"
            self.folders[fid] = (body["name"], body["parents"][0])
            return httpx.Response(200, json={"id": fid})
        if req.method == "POST" and path == "/upload/drive/v3/files":
            assert params["uploadType"] == "multipart" and params["supportsAllDrives"] == "true"
            meta = json.loads(req.content.split(b"\r\n\r\n", 1)[1].split(b"\r\n--", 1)[0])
            self.uploads.append(meta)
            return httpx.Response(200, json={"id": "file"})
        if req.method == "POST" and path.endswith("/permissions"):
            self.permissions.append((path.split("/")[4], json.loads(req.content)))
            return httpx.Response(200, json={})
        return httpx.Response(500, json={"unexpected": str(req.url)})


def make(drive, **kw):
    return GoogleDriveStorage(FakeCreds(), "ROOT", http=httpx.Client(transport=httpx.MockTransport(drive)), **kw)


FILES = [OutputFile("2026-12-05_x_סיכום.docx", b"PK..", DOCX), OutputFile("x.txt", b"hi", "text/plain")]


def test_pasted_folder_link_is_used_and_shared():
    drive = FakeDrive()
    s = make(drive)
    folder = s.validate_folder(f"https://drive.google.com/drive/u/0/folders/{FOLDER_ID}?usp=sharing")
    assert folder == f"id:{FOLDER_ID}"
    link = s.save(folder, FILES, share_with=["dana@org.co.il", "dana@org.co.il", "yossi@org.co.il"])
    assert link == f"https://drive.google.com/drive/folders/{FOLDER_ID}"
    # Word file converted to a Google Doc (no .docx in name), txt kept as-is
    assert drive.uploads[0] == {"name": "2026-12-05_x_סיכום", "parents": [FOLDER_ID], "mimeType": GDOC}
    assert drive.uploads[1] == {"name": "x.txt", "parents": [FOLDER_ID]}
    assert [p[1]["emailAddress"] for p in drive.permissions] == ["dana@org.co.il", "yossi@org.co.il"]


def test_path_creates_nested_folders_once():
    drive = FakeDrive()
    s = make(drive, convert_to_google_docs=False)
    folder = s.validate_folder("הנהלה/2026")
    s.save(folder, FILES)
    s.save(folder, FILES)  # second time reuses the folders
    names = [v[0] for v in drive.folders.values()]
    assert names.count("הנהלה") == 1 and names.count("2026") == 1
    assert drive.uploads[0]["name"].endswith(".docx")


def test_folder_not_shared_or_read_only():
    with pytest.raises(StorageError, match="לא נמצאה"):
        make(FakeDrive()).validate_folder("https://drive.google.com/drive/folders/1ZZZZZZZZZZZZZZZZZZZZZZZZZZ")
    with pytest.raises(StorageError, match="הרשאת עריכה"):
        make(FakeDrive(can_add=False)).validate_folder(FOLDER_ID)


def test_gmail_send():
    sent = {}

    def handler(req):
        sent["url"] = str(req.url)
        sent["raw"] = json.loads(req.content)["raw"]
        return httpx.Response(200, json={"id": "m"})

    s = Settings(_env_file=None, mail_backend="gmail", mail_from="scribe@org.co.il")
    m = Mailer(s, http=httpx.Client(transport=httpx.MockTransport(handler)), auth=FakeCreds())
    m.send("dana@org.co.il", "סיכום ישיבה", "טקסט", "<p>html</p>",
           attachments=[OutputFile("a_סיכום.docx", b"PK", DOCX)])
    assert sent["url"].endswith("/gmail/v1/users/me/messages/send")
    msg = email.message_from_bytes(base64.urlsafe_b64decode(sent["raw"]))
    assert msg["To"] == "dana@org.co.il" and msg["From"] == "scribe@org.co.il"
    assert [p.get_filename() for p in msg.walk() if p.get_filename()] == ["a_סיכום.docx"]
