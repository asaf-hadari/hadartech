"""Turn a Recall transcript (word-level, per participant) into speaker turns."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Turn:
    speaker: str
    start: float  # seconds from start of recording
    end: float
    text: str


def _ts(word: dict, key: str) -> float:
    v = word.get(key)
    if isinstance(v, dict):
        return float(v.get("relative") or 0.0)
    return float(v or 0.0)


def parse_transcript(segments: list[dict], merge_gap: float = 2.0) -> list[Turn]:
    """Each Recall segment: {"participant": {"name": ...}, "words": [{"text", "start_timestamp", "end_timestamp"}]}.

    Consecutive segments of the same speaker separated by < merge_gap seconds are merged.
    """
    turns: list[Turn] = []
    unknown_ids: dict[str, str] = {}
    for seg in segments:
        words = seg.get("words") or []
        text = " ".join(w.get("text", "").strip() for w in words).strip()
        if not text:
            continue
        p = seg.get("participant") or {}
        name = (p.get("name") or "").strip()
        if not name:
            pid = str(p.get("id", len(unknown_ids)))
            name = unknown_ids.setdefault(pid, f"דובר {len(unknown_ids) + 1}")
        start, end = _ts(words[0], "start_timestamp"), _ts(words[-1], "end_timestamp")
        if turns and turns[-1].speaker == name and start - turns[-1].end < merge_gap:
            turns[-1].text += " " + text
            turns[-1].end = end
        else:
            turns.append(Turn(name, start, end, text))
    return turns


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def speakers(turns: list[Turn]) -> list[str]:
    seen: dict[str, None] = {}
    for t in turns:
        seen.setdefault(t.speaker, None)
    return list(seen)


def to_text(turns: list[Turn]) -> str:
    return "\n\n".join(f"[{fmt_time(t.start)}] {t.speaker}: {t.text}" for t in turns)
