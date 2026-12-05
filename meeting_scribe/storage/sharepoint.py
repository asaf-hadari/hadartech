"""SharePoint document library / OneDrive via Microsoft Graph (app-only auth).

Azure AD app permissions needed: Files.ReadWrite.All (or Sites.Selected on the target site).
"""
from __future__ import annotations

import time
from urllib.parse import quote

import httpx

from ..documents import OutputFile
from . import StorageError, clean_relative

GRAPH = "https://graph.microsoft.com/v1.0"


class GraphAuth:
    def __init__(self, tenant_id: str, client_id: str, client_secret: str, http: httpx.Client):
        self._url = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
        self._data = {"client_id": client_id, "client_secret": client_secret,
                      "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"}
        self._http = http
        self._token, self._exp = "", 0.0

    def headers(self) -> dict[str, str]:
        if time.time() > self._exp - 60:
            r = self._http.post(self._url, data=self._data)
            r.raise_for_status()
            j = r.json()
            self._token, self._exp = j["access_token"], time.time() + j.get("expires_in", 3600)
        return {"Authorization": f"Bearer {self._token}"}


class SharePointStorage:
    def __init__(self, tenant_id: str, client_id: str, client_secret: str, drive_id: str,
                 http: httpx.Client | None = None):
        self._http = http or httpx.Client(timeout=120)
        self._auth = GraphAuth(tenant_id, client_id, client_secret, self._http)
        self._drive = drive_id

    def validate_folder(self, folder: str) -> str:
        return "/".join(clean_relative(folder))

    def _item_url(self, path: str) -> str:
        return f"{GRAPH}/drives/{self._drive}/root:/{quote(path)}"

    def save(self, folder: str, files: list[OutputFile], requester_email: str | None = None) -> str:
        path = self.validate_folder(folder)
        for f in files:
            # Simple upload handles files up to 250 MB – far above our documents.
            r = self._http.put(f"{self._item_url(path + '/' + f.name)}:/content",
                               headers={**self._auth.headers(), "Content-Type": f.mime}, content=f.content)
            if r.status_code >= 400:
                raise StorageError(f"SharePoint upload failed ({r.status_code}): {r.text[:300]}")
        r = self._http.get(self._item_url(path), headers=self._auth.headers())
        if r.status_code >= 400:
            raise StorageError(f"SharePoint folder lookup failed ({r.status_code})")
        return r.json()["webUrl"]
