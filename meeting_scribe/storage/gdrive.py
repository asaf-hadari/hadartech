"""Google Drive (service account). The root folder must be shared with the service account
(or be in a shared drive it belongs to)."""
from __future__ import annotations

import json

import httpx

from ..documents import OutputFile
from . import StorageError, clean_relative

API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&supportsAllDrives=true"
FOLDER = "application/vnd.google-apps.folder"


class GoogleDriveStorage:
    def __init__(self, service_account_file: str, root_folder_id: str, http: httpx.Client | None = None):
        from google.oauth2 import service_account  # optional dependency
        self._creds = service_account.Credentials.from_service_account_file(
            service_account_file, scopes=["https://www.googleapis.com/auth/drive"])
        self._root = root_folder_id
        self._http = http or httpx.Client(timeout=120)

    def _headers(self) -> dict[str, str]:
        from google.auth.transport.requests import Request
        if not self._creds.valid:
            self._creds.refresh(Request())
        return {"Authorization": f"Bearer {self._creds.token}"}

    def validate_folder(self, folder: str) -> str:
        return "/".join(clean_relative(folder))

    def _child_folder(self, parent: str, name: str) -> str:
        q = (f"'{parent}' in parents and name = '{name.replace(chr(39), chr(92) + chr(39))}' "
             f"and mimeType = '{FOLDER}' and trashed = false")
        r = self._http.get(API, headers=self._headers(), params={
            "q": q, "fields": "files(id)", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
        r.raise_for_status()
        found = r.json().get("files", [])
        if found:
            return found[0]["id"]
        r = self._http.post(API, headers=self._headers(), params={"supportsAllDrives": "true"},
                            json={"name": name, "mimeType": FOLDER, "parents": [parent]})
        r.raise_for_status()
        return r.json()["id"]

    def save(self, folder: str, files: list[OutputFile]) -> str:
        folder_id = self._root
        for part in self.validate_folder(folder).split("/"):
            folder_id = self._child_folder(folder_id, part)
        for f in files:
            boundary = "meeting-scribe-boundary"
            meta = json.dumps({"name": f.name, "parents": [folder_id]}).encode()
            body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode() + meta +
                    f"\r\n--{boundary}\r\nContent-Type: {f.mime}\r\n\r\n".encode() + f.content +
                    f"\r\n--{boundary}--".encode())
            r = self._http.post(UPLOAD, content=body, headers={
                **self._headers(), "Content-Type": f"multipart/related; boundary={boundary}"})
            if r.status_code >= 400:
                raise StorageError(f"Google Drive upload failed ({r.status_code}): {r.text[:300]}")
        return f"https://drive.google.com/drive/folders/{folder_id}"
