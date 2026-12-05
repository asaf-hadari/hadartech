"""Google Drive storage (Workspace service account).

The requester's "folder" may be either
  * a Drive folder link / folder id they pasted (https://drive.google.com/drive/folders/<id>),
    which must be shared with the service account (or the impersonated user), or
  * a path such as "הנהלה/2026/ישיבות צוות", created under GDRIVE_ROOT_FOLDER_ID.

Service accounts have no storage quota of their own, so the root must be in a Shared Drive,
or GOOGLE_IMPERSONATE_USER must be set (domain-wide delegation) so files are owned by a real user.
"""
from __future__ import annotations

import json
import logging
import re

import httpx

from ..documents import OutputFile
from . import StorageError, clean_relative

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"
GDOC = "application/vnd.google-apps.document"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ALL_DRIVES = {"supportsAllDrives": "true"}

_FOLDER_URL = re.compile(r"drive\.google\.com/.*?(?:folders/|[?&]id=)([A-Za-z0-9_-]{10,})")
_BARE_ID = re.compile(r"^[A-Za-z0-9_-]{25,}$")
ID_PREFIX = "id:"


def folder_url(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


class GoogleDriveStorage:
    def __init__(self, credentials, root_folder_id: str = "", *, share_with_requester: bool = True,
                 share_role: str = "writer", convert_to_google_docs: bool = True,
                 http: httpx.Client | None = None):
        self._creds = credentials  # object with .headers()
        self._root = root_folder_id
        self._share = share_with_requester
        self._role = share_role
        self._convert = convert_to_google_docs
        self._http = http or httpx.Client(timeout=120)

    def _get(self, url: str, **params) -> httpx.Response:
        return self._http.get(url, headers=self._creds.headers(), params={**ALL_DRIVES, **params})

    # -- folder selection -------------------------------------------------------------
    def validate_folder(self, folder: str) -> str:
        folder = folder.strip()
        m = _FOLDER_URL.search(folder)
        folder_id = m.group(1) if m else (folder.removeprefix(ID_PREFIX) if folder.startswith(ID_PREFIX)
                                           or _BARE_ID.match(folder) else None)
        if folder_id:
            self._check_writable(folder_id)
            return ID_PREFIX + folder_id
        if not self._root:
            raise StorageError("יש להדביק קישור לתיקיה ב-Google Drive")
        return "/".join(clean_relative(folder))

    def _check_writable(self, folder_id: str) -> None:
        r = self._get(f"{API}/{folder_id}", fields="id,mimeType,capabilities(canAddChildren)")
        if r.status_code == 404:
            raise StorageError("התיקיה לא נמצאה או שלא שותפה עם חשבון המערכת")
        if r.status_code >= 400:
            raise StorageError(f"שגיאת Google Drive ({r.status_code})")
        meta = r.json()
        if meta.get("mimeType") != FOLDER:
            raise StorageError("הקישור אינו לתיקיה")
        if not (meta.get("capabilities") or {}).get("canAddChildren"):
            raise StorageError("לחשבון המערכת אין הרשאת עריכה בתיקיה – יש לשתף אותה כעורך")

    def _child_folder(self, parent: str, name: str) -> str:
        escaped = name.replace("\\", "\\\\").replace("'", "\\'")
        q = f"'{parent}' in parents and name = '{escaped}' and mimeType = '{FOLDER}' and trashed = false"
        r = self._get(API, q=q, fields="files(id)", includeItemsFromAllDrives="true")
        r.raise_for_status()
        found = r.json().get("files", [])
        if found:
            return found[0]["id"]
        r = self._http.post(API, headers=self._creds.headers(), params=ALL_DRIVES,
                            json={"name": name, "mimeType": FOLDER, "parents": [parent]})
        r.raise_for_status()
        return r.json()["id"]

    def _resolve(self, folder: str) -> str:
        if folder.startswith(ID_PREFIX):
            return folder.removeprefix(ID_PREFIX)
        folder_id = self._root
        for part in folder.split("/"):
            folder_id = self._child_folder(folder_id, part)
        return folder_id

    # -- save ---------------------------------------------------------------------------
    def _upload(self, folder_id: str, f: OutputFile) -> None:
        meta = {"name": f.name, "parents": [folder_id]}
        if self._convert and f.mime == DOCX:
            meta.update(name=f.name.removesuffix(".docx"), mimeType=GDOC)  # Drive converts on upload
        boundary = "meeting-scribe-boundary"
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
                + json.dumps(meta, ensure_ascii=False).encode()
                + f"\r\n--{boundary}\r\nContent-Type: {f.mime}\r\n\r\n".encode() + f.content
                + f"\r\n--{boundary}--".encode())
        r = self._http.post(UPLOAD, content=body, params={"uploadType": "multipart", **ALL_DRIVES},
                            headers={**self._creds.headers(),
                                     "Content-Type": f"multipart/related; boundary={boundary}"})
        if r.status_code >= 400:
            hint = " (חשבון שירות ללא נפח אחסון – יש להשתמש ב-Shared Drive או ב-GOOGLE_IMPERSONATE_USER)" \
                if "storageQuotaExceeded" in r.text else ""
            raise StorageError(f"Google Drive upload failed ({r.status_code}){hint}: {r.text[:300]}")

    def _share_with(self, folder_id: str, email: str) -> None:
        r = self._http.post(f"{API}/{folder_id}/permissions", headers=self._creds.headers(),
                            params={**ALL_DRIVES, "sendNotificationEmail": "false"},
                            json={"type": "user", "role": self._role, "emailAddress": email})
        if r.status_code >= 400:  # e.g. already has access via the Shared Drive – not fatal
            log.warning("could not share folder %s with %s: %s", folder_id, email, r.text[:200])

    def save(self, folder: str, files: list[OutputFile], share_with: list[str] = ()) -> str:
        folder_id = self._resolve(folder)
        for f in files:
            self._upload(folder_id, f)
        if self._share:
            for email in dict.fromkeys(share_with):
                self._share_with(folder_id, email)
        return folder_url(folder_id)
