"""Speech-to-text on our own server with faster-whisper.

Default model: ivrit.ai's Hebrew-tuned Whisper (ivrit-ai/whisper-large-v3-turbo-ct2), downloaded
from Hugging Face on first use. A GPU (CUDA) is strongly recommended: on CPU expect roughly the
meeting's length or longer to transcribe.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class Word:
    start: float
    end: float
    text: str
    speaker: str = ""  # voice label from the engine itself (used when there is no speaking timeline)


class WhisperTranscriber:
    def __init__(self, model: str, device: str = "auto", compute_type: str = "default", beam_size: int = 5):
        self._model_name, self._device, self._compute = model, device, compute_type
        self._beam = beam_size
        self._model = None
        self._lock = threading.Lock()  # one transcription at a time – the model uses the whole GPU/CPU

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel
            log.info("loading Whisper model %s on %s", self._model_name, self._device)
            self._model = WhisperModel(self._model_name, device=self._device, compute_type=self._compute)
        return self._model

    def transcribe(self, audio_path: str, language: str) -> list[Word]:
        with self._lock:
            segments, info = self._load().transcribe(
                audio_path, language=language, word_timestamps=True, vad_filter=True,
                beam_size=self._beam, condition_on_previous_text=False)
            words = [Word(w.start, w.end, w.word.strip()) for seg in segments for w in (seg.words or [])
                     if w.word.strip()]
            log.info("transcribed %.0fs of audio -> %d words", info.duration, len(words))
            return words
