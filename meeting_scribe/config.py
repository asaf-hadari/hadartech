from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- General -----------------------------------------------------------
    public_base_url: str = "http://localhost:8000"  # used to build the webhook URL
    database_path: str = "data/meeting_scribe.db"
    allowed_email_domains: str = ""  # e.g. "hadartech.co.il,example.com" – empty = any
    poll_interval_seconds: int = 60  # fallback polling when webhooks are not reachable
    output_language: str = "he"  # language of the summary / documents

    # --- Recall.ai (meeting bot) ---------------------------------------------
    recall_api_key: str = ""
    recall_region: str = "us-west-2"  # us-west-2 | us-east-1 | eu-central-1 | ap-northeast-1
    recall_webhook_secret: str = ""  # "whsec_..." from the Recall dashboard (Svix)
    bot_name: str = "מתמלל ישיבות"
    transcription_language: str = "he"

    # --- Claude (summary) ------------------------------------------------------
    anthropic_api_key: str = ""
    claude_model: str = "claude-opus-5-5"
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"

    # --- Storage ---------------------------------------------------------------
    storage_backend: Literal["local", "sharepoint", "gdrive"] = "gdrive"
    # local / network share (mounted)
    local_storage_root: str = "data/transcripts"
    local_link_base: str = ""  # e.g. "\\\\fileserver\\meetings" or "https://files.example/meetings"
    # SharePoint / OneDrive via Microsoft Graph
    ms_tenant_id: str = ""
    ms_client_id: str = ""
    ms_client_secret: str = ""
    ms_drive_id: str = ""  # document library (drive) id
    # Google Workspace (Drive + Gmail) – one service account for both
    google_service_account_file: str = ""
    # Act as this Workspace user (domain-wide delegation). Required for a regular "My Drive"
    # because service accounts have no storage quota; optional when using a Shared Drive.
    google_impersonate_user: str = ""
    gdrive_root_folder_id: str = ""  # Shared Drive / folder under which requester folders are created
    gdrive_share_with_requester: bool = True  # give the requester access to the folder
    gdrive_share_role: Literal["reader", "commenter", "writer"] = "writer"
    gdrive_convert_to_google_docs: bool = True  # store Word files as Google Docs

    # --- Email -----------------------------------------------------------------
    mail_backend: Literal["gmail", "smtp", "graph", "console"] = "gmail"
    mail_from: str = "meeting-scribe@example.com"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True

    @property
    def recall_base_url(self) -> str:
        return f"https://{self.recall_region}.recall.ai/api/v1"

    @property
    def allowed_domains(self) -> list[str]:
        return [d.strip().lower() for d in self.allowed_email_domains.split(",") if d.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
