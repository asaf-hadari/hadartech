"""Credentials for Google APIs (Drive, Gmail).

Two kinds:
* Google Workspace – a service account with domain-wide delegation, acting as a Workspace user.
* Personal (free) Google account – a refresh token from a one-time OAuth consent of the account
  (see google_connect.py). Drive files and mail then belong to that account.
"""
from __future__ import annotations

import os

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
USER_SCOPES = [DRIVE_SCOPE, GMAIL_SEND_SCOPE]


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


class GoogleUserCredentials(GoogleCredentials):
    """A personal account's stored OAuth consent (authorized_user JSON with a refresh token)."""

    def __init__(self, token_file: str, scopes: list[str]):
        from google.oauth2.credentials import Credentials

        self._creds = Credentials.from_authorized_user_file(token_file, scopes=scopes)


def google_credentials(settings, scopes: list[str], subject: str = "") -> GoogleCredentials:
    """The personal-account token when configured and present, else the Workspace service account."""
    token = settings.google_user_token_file
    if token and os.path.exists(token):
        return GoogleUserCredentials(token, scopes)
    if not settings.google_service_account_file:
        raise RuntimeError("Google is not connected: set GOOGLE_SERVICE_ACCOUNT_FILE (Workspace) or "
                           "run `python -m meeting_scribe.google_connect` (personal account)")
    return GoogleCredentials(settings.google_service_account_file, scopes, subject)
