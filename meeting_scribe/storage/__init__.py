"""Where transcript files are saved. Every backend returns a link to the folder."""
from __future__ import annotations

from typing import Protocol

from ..config import Settings
from ..documents import OutputFile


class StorageError(RuntimeError):
    pass


class Storage(Protocol):
    def validate_folder(self, folder: str) -> str:
        """Normalize/validate a requester-supplied folder; raise StorageError if not allowed."""

    def save(self, folder: str, files: list[OutputFile], share_with: list[str] = ()) -> str:
        """Save files into folder (creating it), give share_with access, return a link to the folder."""


def clean_relative(folder: str) -> list[str]:
    """Split a requester folder into safe path parts (no '..', no absolute paths)."""
    parts = [p.strip() for p in folder.replace("\\", "/").split("/") if p.strip() not in ("", ".")]
    if not parts:
        raise StorageError("יש לציין תיקיה")
    for p in parts:
        if p == ".." or any(ch in p for ch in '<>:"|?*') or p.startswith("~"):
            raise StorageError(f"שם תיקיה לא חוקי: {p}")
    return parts


def make_storage(settings: Settings) -> Storage:
    if settings.storage_backend == "local":
        from .local import LocalStorage
        return LocalStorage(settings.local_storage_root, settings.local_link_base)
    if settings.storage_backend == "sharepoint":
        from .sharepoint import SharePointStorage
        return SharePointStorage(settings.ms_tenant_id, settings.ms_client_id,
                                 settings.ms_client_secret, settings.ms_drive_id)
    if settings.storage_backend == "gdrive":
        from ..google_auth import DRIVE_SCOPE, GoogleCredentials
        from .gdrive import GoogleDriveStorage
        creds = GoogleCredentials(settings.google_service_account_file, [DRIVE_SCOPE],
                                  settings.google_impersonate_user)
        return GoogleDriveStorage(creds, settings.gdrive_root_folder_id,
                                  share_with_requester=settings.gdrive_share_with_requester,
                                  share_role=settings.gdrive_share_role,
                                  convert_to_google_docs=settings.gdrive_convert_to_google_docs)
    raise ValueError(settings.storage_backend)
