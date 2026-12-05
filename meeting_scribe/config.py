from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- General -----------------------------------------------------------
    public_base_url: str = "http://localhost:8000"  # e.g. https://scribe.example.co.il (login redirect)
    database_path: str = "data/meeting_scribe.db"
    # Sign in with Google (OAuth client from Google Cloud Console). Empty client id = no login (dev only).
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    session_secret: str = ""  # random string; empty = random per start (users re-login after restarts)
    allowed_email_domains: str = ""  # e.g. "hadartech.co.il,example.com" – empty = any
    # Individual addresses allowed in addition to the domains (e.g. personal gmail.com testers).
    allowed_emails: str = ""
    scheduler_interval_seconds: int = 10  # how often to start due bots / collect finished ones
    output_language: str = "he"  # language of the summary / documents

    # --- Meeting bot (Google Meet, runs on this server) --------------------------
    bot_name: str = "מתמלל ישיבות"
    bot_profile_dir: str = ""        # Chrome profile signed into the bot's Google account (bot/login.py)
    chrome_executable: str = ""      # e.g. /usr/bin/google-chrome; empty = Playwright's Chromium
    max_concurrent_bots: int = 2     # each bot ≈ 1 CPU core + 1 GB RAM
    bot_lobby_timeout: float = 600   # seconds waiting to be admitted
    bot_wait_for_others: float = 900  # seconds in an empty call before giving up
    bot_alone_timeout: float = 90    # leave this long after the last participant left
    bot_max_duration: float = 4 * 3600
    bot_announce_text: str = "שלום, אני בוט התמלול. הישיבה מוקלטת ומתומללת לצורך סיכום."
    meet_speaking_selector: str = ""  # override MeetSelectors.speaking after calibration
    meet_tile_name_selector: str = ""
    recordings_dir: str = "data/recordings"
    keep_audio: bool = False         # delete the recording after a successful run
    save_audio_to_folder: bool = False  # also upload audio.flac next to the transcript

    # --- Models: chosen by the organization ("provider:model", comma-separated, first = default) --
    # See meeting_scribe/providers/__init__.py for all providers.
    transcription_engines: str = "whisper:ivrit-ai/whisper-large-v3-turbo-ct2"
    summary_models: str = "anthropic:claude-opus-5-5"
    allow_requester_model_choice: bool = True  # show the lists in the order form

    # --- Speech-to-text ------------------------------------------------------------------
    transcription_language: str = "he"
    whisper_device: str = "auto"     # cuda | cpu | auto
    whisper_compute_type: str = "default"  # e.g. float16 on GPU, int8 on CPU
    speaker_lag_seconds: float = 0.3  # Meet's speaking indicator lags the audio

    # --- Provider connections ---------------------------------------------------------------
    # Anthropic Claude API
    anthropic_api_key: str = ""
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    # If a Claude model declines (safety classifier), retry on this model; empty = off.
    claude_refusal_fallback_model: str = "claude-opus-4-8"
    # Amazon (Bedrock / Transcribe): credentials from the standard AWS chain
    # (AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY, AWS_PROFILE, or the server's IAM role)
    aws_region: str = "us-east-1"
    aws_transcribe_bucket: str = ""  # S3 bucket for Amazon Transcribe (audio deleted after use)
    # Google Vertex AI (Gemini enterprise / Claude on Vertex): uses GOOGLE_SERVICE_ACCOUNT_FILE or ADC
    google_cloud_project: str = ""
    google_cloud_location: str = "global"
    gemini_api_key: str = ""  # alternative to Vertex AI: Gemini Developer API key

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
    # Alternative for a personal (free) Google account, which has no service-account delegation:
    # a one-time OAuth consent of that account, created by `python -m meeting_scribe.google_connect`.
    # Used for Drive and Gmail when the file exists; files are saved in, and mail sent from, that account.
    google_user_token_file: str = ""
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
    def allowed_domains(self) -> list[str]:
        return [d.strip().lower() for d in self.allowed_email_domains.split(",") if d.strip()]

    @property
    def allowed_email_list(self) -> list[str]:
        return [e.strip().lower() for e in self.allowed_emails.split(",") if e.strip()]

    def email_allowed(self, email: str, hd: str | None = None, check_hd: bool = False) -> bool:
        """No restriction configured = anyone. Otherwise a listed address, or an address of an
        allowed domain (with check_hd: a Google Workspace account of that domain)."""
        email = email.lower()
        if not self.allowed_domains and not self.allowed_email_list:
            return True
        if email in self.allowed_email_list:
            return True
        domain = email.rpartition("@")[2]
        return domain in self.allowed_domains and (not check_hd or hd in self.allowed_domains)


@lru_cache
def get_settings() -> Settings:
    return Settings()
