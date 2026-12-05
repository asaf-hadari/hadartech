"""Model catalog: which transcription engines and summary models this deployment offers.

The organization lists them in settings as "provider:model", optionally with a display name
"Name=provider:model" (comma-separated, first = default):

  SUMMARY_MODELS=anthropic:claude-opus-5-5,bedrock:anthropic.claude-opus-5-5,gemini:gemini-2.5-pro
  TRANSCRIPTION_ENGINES=whisper:ivrit-ai/whisper-large-v3-turbo-ct2,aws-transcribe:he-IL,gemini:gemini-2.5-pro

Summary providers
  anthropic      Claude API (api.anthropic.com)                     ANTHROPIC_API_KEY
  bedrock        Amazon Bedrock in the org's AWS account:           AWS credentials + AWS_REGION
                 "anthropic.claude-*" models via the Anthropic SDK, any other model via Converse
  vertex-claude  Claude on Google Vertex AI (org's GCP project)     GOOGLE_CLOUD_PROJECT
  gemini         Gemini on Vertex AI (enterprise) or Gemini API key GOOGLE_CLOUD_PROJECT or GEMINI_API_KEY
Transcription providers
  whisper        faster-whisper on this server (audio never leaves it)
  aws-transcribe Amazon Transcribe in the org's AWS account          AWS_TRANSCRIBE_BUCKET
  gemini         Gemini audio transcription (Vertex AI / API key)
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable

from ..config import Settings

SUMMARY_PROVIDERS = {
    "anthropic": "Anthropic Claude API",
    "bedrock": "Amazon Bedrock",
    "vertex-claude": "Google Vertex AI (Claude)",
    "gemini": "Google Gemini",
}
TRANSCRIPTION_PROVIDERS = {
    "whisper": "Whisper – שרת מקומי",
    "aws-transcribe": "Amazon Transcribe",
    "gemini": "Google Gemini",
}


class ModelChoiceError(ValueError):
    pass


@dataclass(frozen=True)
class ModelSpec:
    provider: str
    model: str
    label: str = ""

    @classmethod
    def parse(cls, text: str, providers: dict[str, str]) -> "ModelSpec":
        label, _, spec = text.strip().rpartition("=")
        provider, _, model = spec.strip().partition(":")
        if provider not in providers or not model:
            raise ModelChoiceError(f"unknown model '{text}' – expected one of {', '.join(providers)}:<model>")
        return cls(provider, model, label.strip())

    @property
    def id(self) -> str:
        return f"{self.provider}:{self.model}"


def _parse_list(text: str, providers: dict[str, str]) -> list[ModelSpec]:
    specs = [ModelSpec.parse(t, providers) for t in text.split(",") if t.strip()]
    if not specs:
        raise ModelChoiceError("no models configured")
    return specs


# -- client factories (lazy imports: only the SDKs you use need to be installed) ------------------

def _google_credentials(s: Settings):
    if not s.google_service_account_file:
        return None  # Application Default Credentials
    from google.oauth2 import service_account
    return service_account.Credentials.from_service_account_file(
        s.google_service_account_file, scopes=["https://www.googleapis.com/auth/cloud-platform"])


def _gemini_client(s: Settings):
    from google import genai
    if s.google_cloud_project:
        return genai.Client(vertexai=True, project=s.google_cloud_project, location=s.google_cloud_location,
                            credentials=_google_credentials(s))
    if s.gemini_api_key:
        return genai.Client(api_key=s.gemini_api_key)
    raise ModelChoiceError("Gemini needs GOOGLE_CLOUD_PROJECT (Vertex AI) or GEMINI_API_KEY")


def _refusal_middleware(s: Settings, model_prefix: str = "") -> list:
    if not s.claude_refusal_fallback_model:
        return []
    from anthropic import BetaRefusalFallbackMiddleware
    return [BetaRefusalFallbackMiddleware([{"model": model_prefix + s.claude_refusal_fallback_model}])]


def default_summary_factory(spec: ModelSpec, s: Settings):
    from .json_models import BedrockConverseJsonModel, ClaudeJsonModel, GeminiJsonModel
    if spec.provider == "anthropic":
        import anthropic
        return ClaudeJsonModel(anthropic.Anthropic(api_key=s.anthropic_api_key or None), spec.model,
                               s.claude_effort, server_fallbacks=bool(s.claude_refusal_fallback_model))
    if spec.provider == "bedrock":
        if "anthropic.claude" in spec.model:
            import anthropic
            client = anthropic.AnthropicBedrockMantle(aws_region=s.aws_region,
                                                      middleware=_refusal_middleware(s, "anthropic."))
            return ClaudeJsonModel(client, spec.model, s.claude_effort)
        import boto3
        return BedrockConverseJsonModel(boto3.client("bedrock-runtime", region_name=s.aws_region), spec.model)
    if spec.provider == "vertex-claude":
        import anthropic
        client = anthropic.AnthropicVertex(project_id=s.google_cloud_project, region=s.google_cloud_location,
                                           credentials=_google_credentials(s), middleware=_refusal_middleware(s))
        return ClaudeJsonModel(client, spec.model, s.claude_effort)
    if spec.provider == "gemini":
        return GeminiJsonModel(_gemini_client(s), spec.model)
    raise ModelChoiceError(spec.id)


def default_transcriber_factory(spec: ModelSpec, s: Settings):
    from .transcribers import AwsTranscribeTranscriber, GeminiTranscriber, WhisperTranscriber
    if spec.provider == "whisper":
        return WhisperTranscriber(spec.model, s.whisper_device, s.whisper_compute_type)
    if spec.provider == "aws-transcribe":
        import boto3
        return AwsTranscribeTranscriber(boto3.client("transcribe", region_name=s.aws_region),
                                        boto3.client("s3", region_name=s.aws_region),
                                        s.aws_transcribe_bucket, language_code=spec.model)
    if spec.provider == "gemini":
        return GeminiTranscriber(_gemini_client(s), spec.model)
    raise ModelChoiceError(spec.id)


class ModelRegistry:
    def __init__(self, settings: Settings,
                 summary_factory: Callable[[ModelSpec, Settings], Any] = default_summary_factory,
                 transcriber_factory: Callable[[ModelSpec, Settings], Any] = default_transcriber_factory):
        self.s = settings
        self.summary_specs = _parse_list(settings.summary_models, SUMMARY_PROVIDERS)
        self.transcription_specs = _parse_list(settings.transcription_engines, TRANSCRIPTION_PROVIDERS)
        self._summary_factory, self._transcriber_factory = summary_factory, transcriber_factory
        self._cache: dict[tuple[str, str], Any] = {}
        self._lock = threading.Lock()

    def options(self) -> dict:
        def opts(specs, names):
            return [{"id": sp.id, "label": sp.label or f"{names[sp.provider]} · {sp.model}"} for sp in specs]
        return {"summary": opts(self.summary_specs, SUMMARY_PROVIDERS),
                "transcription": opts(self.transcription_specs, TRANSCRIPTION_PROVIDERS),
                "requester_can_choose": self.s.allow_requester_model_choice}

    def resolve(self, kind: str, requested: str | None) -> str:
        """Validate a requested model id against the allowed list; None/empty -> default."""
        specs = self.summary_specs if kind == "summary" else self.transcription_specs
        if not requested or not self.s.allow_requester_model_choice:
            return specs[0].id
        if requested not in {sp.id for sp in specs}:
            raise ModelChoiceError(f"המודל '{requested}' אינו מאושר לשימוש")
        return requested

    def _get(self, kind: str, spec_id: str | None):
        specs = self.summary_specs if kind == "summary" else self.transcription_specs
        providers = SUMMARY_PROVIDERS if kind == "summary" else TRANSCRIPTION_PROVIDERS
        spec = ModelSpec.parse(spec_id, providers) if spec_id else specs[0]
        spec = ModelSpec(spec.provider, spec.model)  # cache by provider:model only
        key = (kind, spec.id)
        with self._lock:
            if key not in self._cache:
                factory = self._summary_factory if kind == "summary" else self._transcriber_factory
                self._cache[key] = factory(spec, self.s)
            return self._cache[key]

    def summary_model(self, spec_id: str | None):
        return self._get("summary", spec_id)

    def transcriber(self, spec_id: str | None):
        return self._get("transcription", spec_id)
