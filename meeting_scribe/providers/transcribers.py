"""Speech-to-text engines. Every class has  transcribe(audio_path, language) -> list[Word]."""
from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from ..asr import Word, WhisperTranscriber  # noqa: F401  (re-exported: local engine)

log = logging.getLogger(__name__)

LOCALES = {"he": "he-IL", "en": "en-US", "ar": "ar-SA", "ru": "ru-RU", "fr": "fr-FR"}


class TranscriptionError(RuntimeError):
    pass


def split_text_to_words(start: float, end: float, text: str, speaker: str = "") -> list[Word]:
    """Spread a timed segment over its words, proportionally to word length."""
    tokens = text.split()
    if not tokens:
        return []
    total = sum(len(t) for t in tokens)
    words, t = [], start
    for tok in tokens:
        dur = (end - start) * len(tok) / total
        words.append(Word(round(t, 3), round(t + dur, 3), tok, speaker))
        t += dur
    return words


class AwsTranscribeTranscriber:
    """Amazon Transcribe (batch). Audio is uploaded to the organization's S3 bucket, transcribed in
    its AWS account, and both the audio and the result are deleted from S3 afterwards."""

    def __init__(self, transcribe: Any, s3: Any, bucket: str, language_code: str = "",
                 poll_seconds: float = 10, timeout: float = 3 * 3600):
        if not bucket:
            raise TranscriptionError("AWS_TRANSCRIBE_BUCKET is not set")
        self.transcribe_client, self.s3, self.bucket = transcribe, s3, bucket
        self.language_code, self.poll, self.timeout = language_code, poll_seconds, timeout

    def transcribe(self, audio_path: str, language: str) -> list[Word]:
        job = f"meeting-scribe-{uuid.uuid4().hex}"
        audio_key, out_key = f"meeting-scribe/{job}.flac", f"meeting-scribe/{job}.json"
        self.s3.upload_file(audio_path, self.bucket, audio_key)
        try:
            self.transcribe_client.start_transcription_job(
                TranscriptionJobName=job, LanguageCode=self.language_code or LOCALES.get(language, language),
                MediaFormat="flac", Media={"MediaFileUri": f"s3://{self.bucket}/{audio_key}"},
                OutputBucketName=self.bucket, OutputKey=out_key)
            deadline = time.time() + self.timeout
            while True:
                status = self.transcribe_client.get_transcription_job(TranscriptionJobName=job)
                state = status["TranscriptionJob"]["TranscriptionJobStatus"]
                if state == "COMPLETED":
                    break
                if state == "FAILED":
                    raise TranscriptionError(status["TranscriptionJob"].get("FailureReason", "failed"))
                if time.time() > deadline:
                    raise TranscriptionError("Amazon Transcribe timed out")
                time.sleep(self.poll)
            data = json.loads(self.s3.get_object(Bucket=self.bucket, Key=out_key)["Body"].read())
            return self.parse(data)
        finally:
            for key in (audio_key, out_key):
                try:
                    self.s3.delete_object(Bucket=self.bucket, Key=key)
                except Exception:  # noqa: BLE001
                    log.warning("could not delete s3://%s/%s", self.bucket, key)
            try:
                self.transcribe_client.delete_transcription_job(TranscriptionJobName=job)
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def parse(data: dict) -> list[Word]:
        words: list[Word] = []
        for item in data["results"]["items"]:
            content = item["alternatives"][0]["content"]
            if item["type"] == "punctuation":
                if words:
                    words[-1].text += content
            else:
                words.append(Word(float(item["start_time"]), float(item["end_time"]), content))
        return words


GEMINI_SEGMENTS_SCHEMA = {
    "type": "object",
    "properties": {"segments": {"type": "array", "items": {
        "type": "object",
        "properties": {"start": {"type": "number"}, "end": {"type": "number"}, "text": {"type": "string"},
                       "speaker": {"type": "string"}},
        "required": ["start", "end", "text"]}}},
    "required": ["segments"],
}


class GeminiTranscriber:
    """Gemini audio understanding. Audio is sent in chunks (default 10 min) so it fits in a request.
    Timestamps are per segment (less precise than Whisper/Transcribe word timings)."""

    def __init__(self, client: Any, model: str, chunk_seconds: int = 600):
        self.client, self.model, self.chunk = client, model, chunk_seconds

    def _chunks(self, audio_path: str, tmp: Path) -> list[Path]:
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", audio_path, "-f", "segment",
                        "-segment_time", str(self.chunk), "-ac", "1", "-ar", "16000", "-c:a", "flac",
                        str(tmp / "chunk%04d.flac")], check=True)
        return sorted(tmp.glob("chunk*.flac"))

    def transcribe(self, audio_path: str, language: str) -> list[Word]:
        from google.genai import types

        prompt = (f"Transcribe this meeting audio verbatim in its spoken language ({language}). "
                  "Split into short segments at pauses or speaker changes. For each segment give start and "
                  "end in seconds from the beginning of THIS audio clip. Do not translate or summarize. "
                  "Label each segment's voice as speaker: \"Speaker 1\", \"Speaker 2\"… in order of first "
                  "appearance, or by name when a speaker is clearly addressed or introduces themselves.")
        words: list[Word] = []
        with tempfile.TemporaryDirectory() as tmp:
            for i, chunk in enumerate(self._chunks(audio_path, Path(tmp))):
                resp = self.client.models.generate_content(
                    model=self.model,
                    contents=[types.Part.from_bytes(data=chunk.read_bytes(), mime_type="audio/flac"), prompt],
                    config=types.GenerateContentConfig(response_mime_type="application/json",
                                                       response_json_schema=GEMINI_SEGMENTS_SCHEMA))
                if not resp.text:
                    raise TranscriptionError("Gemini returned no transcript")
                offset = i * self.chunk
                for seg in json.loads(resp.text)["segments"]:
                    words += split_text_to_words(offset + float(seg["start"]), offset + float(seg["end"]),
                                                 seg["text"], (seg.get("speaker") or "").strip())
        return words
