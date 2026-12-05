"""Try transcription and summary on a recording file, without the Meet bot, Drive or e-mail.

    python -m meeting_scribe.try_file meeting.m4a [--engine gemini:gemini-2.5-flash]
                                                   [--model gemini:gemini-2.5-flash] [--out results]

Any audio/video file ffmpeg reads (m4a, mp3, wav, mp4…). Models default to the first entry of
TRANSCRIPTION_ENGINES / SUMMARY_MODELS in .env; --engine / --model take a spec or a label from
those lists, or any provider:model. Writes the same Word/text files the app saves to Drive.
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
from pathlib import Path

from .align import assign_speakers
from .config import get_settings
from .documents import build_outputs
from .providers import ModelRegistry
from .summarizer import Summarizer
from .transcript import parse_transcript, speakers, to_text


def _spec(registry: ModelRegistry, kind: str, wanted: str | None) -> str | None:
    """A label from the configured list, or any provider:model spec as is."""
    for o in registry.options()[kind] if wanted else []:
        if wanted == o["label"]:
            return o["id"]
    return wanted or None


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio")
    ap.add_argument("--engine", help="transcription engine")
    ap.add_argument("--model", help="summary model")
    ap.add_argument("--title", default="")
    ap.add_argument("--out", default="results")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    s = get_settings()
    registry = ModelRegistry(s)
    engine = _spec(registry, "transcription", a.engine)
    model = _spec(registry, "summary", a.model)
    lang = s.output_language

    print("מתמלל…")
    words = registry.transcriber(engine).transcribe(a.audio, s.transcription_language)
    segments = assign_speakers(words, [])
    turns = parse_transcript(segments)
    if not turns:
        raise SystemExit("לא זוהה דיבור בהקלטה")
    participants = speakers(turns)
    print(f"תומללו {len(words)} מילים, {len(participants)} דוברים. מסכם…")

    date = dt.date.today().isoformat()
    summary = Summarizer(registry.summary_model(model), lang).summarize(
        to_text(turns), meeting_title=a.title, participants=participants, meeting_date=date)
    job = {"title": a.title, "requester_name": "בדיקה מקובץ", "requester_email": "", "meeting_url": a.audio,
           "transcription_engine": engine or registry.resolve("transcription", None),
           "summary_model": model or registry.resolve("summary", None)}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for f in build_outputs(job=job, turns=turns, raw_transcript=segments, summary=summary,
                           participants=participants, meeting_date=date, lang=lang):
        (out / f.name).write_bytes(f.content)
        print(" ", out / f.name)
    print("\n" + (summary.get("executive_summary") or ""))
    for item in summary.get("action_items", []):
        print(f"  • {item.get('task')} — {item.get('owner') or '?'}")


if __name__ == "__main__":
    main()
