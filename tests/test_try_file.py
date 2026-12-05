"""Recording-file trial: Gemini voice labels become speakers; Word files and summary are written."""
import json
import subprocess

from meeting_scribe import try_file
from meeting_scribe.align import assign_speakers
from meeting_scribe.asr import Word
from meeting_scribe.config import Settings
from meeting_scribe.providers import ModelRegistry


def test_engine_voice_labels_used_without_timeline():
    words = [Word(0, 1, "שלום", "Speaker 1"), Word(1, 2, "לכולם", "Speaker 1"),
             Word(3, 4, "תודה", "Speaker 2"), Word(4, 5, "רבה", "דנה")]
    names = [seg["participant"]["name"] for seg in assign_speakers(words, [])]
    assert names == ["דובר 1", "דובר 2", "דנה"]


class FakeTranscriber:
    def transcribe(self, path, language):
        return [Word(0, 1, "שלום", "Speaker 1"), Word(1, 2, "לכולם", "Speaker 1"),
                Word(3, 4, "נסגור", "Speaker 2"), Word(4, 5, "עד", "Speaker 2"), Word(5, 6, "שישי", "Speaker 2")]


class FakeModel:
    def __init__(self):
        self.prompt = ""

    def generate_json(self, system, user, schema):
        self.prompt = user
        return {"title": "ישיבת בדיקה", "executive_summary": "סוכם לסגור עד שישי.", "topics": [],
                "decisions": ["לסגור עד שישי"], "open_questions": [], "next_steps": [],
                "action_items": [{"task": "לסגור את הפרויקט", "owner": "דובר 2", "due": "שישי", "notes": ""}]}


def test_try_file_writes_outputs(tmp_path, monkeypatch, capsys):
    model = FakeModel()
    seen = {}

    def registry(settings):
        def summary_factory(spec, s):
            seen["summary"] = spec.id
            return model

        def transcriber_factory(spec, s):
            seen["engine"] = spec.id
            return FakeTranscriber()
        return ModelRegistry(settings, summary_factory, transcriber_factory)

    s = Settings(_env_file=None, summary_models="Gemini מהיר=gemini:gemini-2.5-flash",
                 transcription_engines="gemini:gemini-2.5-flash")
    monkeypatch.setattr(try_file, "get_settings", lambda: s)
    monkeypatch.setattr(try_file, "ModelRegistry", registry)
    audio = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=1", str(audio)], check=True)

    try_file.main([str(audio), "--model", "Gemini מהיר", "--engine", "gemini:gemini-2.5-pro",
                   "--out", str(tmp_path / "out")])
    assert seen == {"summary": "gemini:gemini-2.5-flash", "engine": "gemini:gemini-2.5-pro"}
    assert "דובר 1" in model.prompt and "דובר 2" in model.prompt
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert any(n.endswith("_סיכום.docx") for n in names) and any(n.endswith("_תמלול.docx") for n in names)
    raw = json.loads(next((tmp_path / "out").glob("*_raw.json")).read_text())
    assert raw["summary"]["action_items"][0]["owner"] == "דובר 2"
    assert "לסגור את הפרויקט" in capsys.readouterr().out
