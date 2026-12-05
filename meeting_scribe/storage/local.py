"""Local disk or a mounted network share (SMB/NFS). Folders are relative to a root."""
from __future__ import annotations

from pathlib import Path

from ..documents import OutputFile
from . import StorageError, clean_relative


class LocalStorage:
    def __init__(self, root: str, link_base: str = ""):
        self.root = Path(root).resolve()
        self.link_base = link_base.rstrip("/\\")

    def validate_folder(self, folder: str) -> str:
        parts = clean_relative(folder)
        target = self.root.joinpath(*parts).resolve()
        if self.root not in target.parents and target != self.root:
            raise StorageError("התיקיה חייבת להיות בתוך תיקיית הבסיס")
        return "/".join(parts)

    def save(self, folder: str, files: list[OutputFile], requester_email: str | None = None) -> str:
        rel = self.validate_folder(folder)
        target = self.root / rel
        target.mkdir(parents=True, exist_ok=True)
        for f in files:
            (target / f.name).write_bytes(f.content)
        if self.link_base:
            sep = "\\" if self.link_base.startswith("\\\\") else "/"
            return self.link_base + sep + rel.replace("/", sep)
        return target.as_uri()
