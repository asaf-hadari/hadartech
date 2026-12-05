"""Attach a speaker name to every transcribed word using the bot's speaking timeline.

The bot logs events {"t": seconds-from-recording-start, "speaking": [names]} whenever the set of
participants shown as speaking changes. Meet's indicator lags the audio a little, so the
timeline is shifted earlier by `lag`. Output uses the same segment format as transcript.py expects.
"""
from __future__ import annotations

import re

from .asr import Word

UNKNOWN = "דובר לא מזוהה"


def speaker_intervals(events: list[dict], lag: float = 0.3) -> list[tuple[float, float, tuple[str, ...]]]:
    evs = sorted(events, key=lambda e: e["t"])
    out = []
    for i, e in enumerate(evs):
        if not e["speaking"]:
            continue
        end = evs[i + 1]["t"] if i + 1 < len(evs) else float("inf")
        out.append((e["t"] - lag, end - lag, tuple(e["speaking"])))
    return out


def _speaker_for(w: Word, intervals, tolerance: float) -> str | None:
    overlap: dict[str, float] = {}
    for s, e, names in intervals:
        o = min(e, w.end) - max(s, w.start)
        if o > 0:
            for n in names:
                overlap[n] = overlap.get(n, 0.0) + o
    if overlap:
        return max(overlap, key=overlap.get)
    # Indicator flickers off between words: take the nearest speaker within tolerance.
    best, dist = None, tolerance
    for s, e, names in intervals:
        d = max(s - w.end, w.start - e, 0.0)
        if d <= dist:
            best, dist = names[0], d
    return best


def _hebrew_label(label: str) -> str:
    m = re.fullmatch(r"(?:speaker|דובר)\s*(\d+)", label.strip(), re.I)
    return f"דובר {m.group(1)}" if m else label.strip()


def assign_speakers(words: list[Word], events: list[dict], *, lag: float = 0.3,
                    tolerance: float = 1.5, max_gap: float = 1.5) -> list[dict]:
    intervals = speaker_intervals(events, lag)
    if intervals:
        labels = [_speaker_for(w, intervals, tolerance) for w in words]
    else:  # no speaking timeline (e.g. an uploaded recording): the engine's own voice labels
        labels = [_hebrew_label(w.speaker) or None for w in words]

    # Fill gaps (None) from the previous word, or the next one at the start.
    for i in range(len(labels)):
        if labels[i] is None and i > 0:
            labels[i] = labels[i - 1]
    for i in range(len(labels) - 2, -1, -1):
        if labels[i] is None:
            labels[i] = labels[i + 1]
    # Remove 1–2 word islands inside another speaker's run (indicator noise / crosstalk).
    runs: list[list[int]] = []
    for i, lab in enumerate(labels):
        if runs and labels[runs[-1][0]] == lab:
            runs[-1].append(i)
        else:
            runs.append([i])
    for k in range(1, len(runs) - 1):
        prev_lab, next_lab = labels[runs[k - 1][0]], labels[runs[k + 1][0]]
        if len(runs[k]) <= 2 and prev_lab == next_lab:
            for i in runs[k]:
                labels[i] = prev_lab

    segments: list[dict] = []
    for w, lab in zip(words, labels):
        name = lab or UNKNOWN
        word = {"text": w.text, "start_timestamp": {"relative": w.start}, "end_timestamp": {"relative": w.end}}
        last = segments[-1] if segments else None
        if (last and last["participant"]["name"] == name
                and w.start - last["words"][-1]["end_timestamp"]["relative"] <= max_gap):
            last["words"].append(word)
        else:
            segments.append({"participant": {"id": name, "name": name}, "words": [word]})
    return segments
