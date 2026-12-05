"""Service-account credentials for Google Workspace APIs (Drive, Gmail)."""
from __future__ import annotations

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


class GoogleCredentials:
    """Wraps google-auth credentials and hands out fresh Authorization headers."""

    def __init__(self, service_account_file: str, scopes: list[str], subject: str = ""):
        from google.oauth2 import service_account  # optional dependency

        creds = service_account.Credentials.from_service_account_file(service_account_file, scopes=scopes)
        self._creds = creds.with_subject(subject) if subject else creds

    def headers(self) -> dict[str, str]:
        from google.auth.transport.requests import Request

        if not self._creds.valid:
            self._creds.refresh(Request())
        return {"Authorization": f"Bearer {self._creds.token}"}
