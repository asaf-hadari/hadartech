"""Model choice: registry, API, and each provider's real SDK request against a local mock server."""
import io
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import boto3
import pytest
from botocore.stub import Stubber

from meeting_scribe.config import Settings
from meeting_scribe.providers import (ModelChoiceError, ModelRegistry, ModelSpec, SUMMARY_PROVIDERS,
                                      default_summary_factory)
from meeting_scribe.providers.json_models import (BedrockConverseJsonModel, ClaudeJsonModel, GeminiJsonModel,
                                                  ModelError, extract_json)
from meeting_scribe.providers.transcribers import AwsTranscribeTranscriber, GeminiTranscriber, split_text_to_words
from meeting_scribe.summarizer import SUMMARY_SCHEMA, Summarizer

SUMMARY = {"title": "t", "executive_summary": "s", "topics": [], "decisions": ["d"],
           "action_items": [{"task": "x", "owner": "דנה", "due": "", "notes": ""}],
           "open_questions": [], "next_steps": ""}


# -- local mock server that answers like the Claude Messages API (SSE) or Gemini (JSON) -------------
class Mock:
    def __init__(self):
        self.requests = []

    def __enter__(self):
        mock = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])) or b"{}")
                mock.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                if ":generateContent" in self.path:  # Gemini
                    payload = {"candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(SUMMARY)}]},
                                               "finishReason": "STOP"}]}
                    data = json.dumps(payload).encode()
                    self.send_response(200)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                text = json.dumps(SUMMARY)  # Claude streaming
                events = [
                    ("message_start", {"type": "message_start", "message": {
                        "id": "m", "type": "message", "role": "assistant", "model": body.get("model", "x"),
                        "content": [], "stop_reason": None, "stop_sequence": None,
                        "usage": {"input_tokens": 1, "output_tokens": 0}}}),
                    ("content_block_start", {"type": "content_block_start", "index": 0,
                                             "content_block": {"type": "text", "text": ""}}),
                    ("content_block_delta", {"type": "content_block_delta", "index": 0,
                                             "delta": {"type": "text_delta", "text": text}}),
                    ("content_block_stop", {"type": "content_block_stop", "index": 0}),
                    ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn",
                                       "stop_sequence": None}, "usage": {"output_tokens": 5}}),
                    ("message_stop", {"type": "message_stop"}),
                ]
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                for e, d in events:
                    self.wfile.write(f"event: {e}\ndata: {json.dumps(d)}\n\n".encode())

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        return self

    def __exit__(self, *a):
        self.srv.shutdown()


@pytest.fixture(autouse=True)
def no_proxy(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")


def settings(**kw):
    return Settings(_env_file=None, **kw)


# -- registry ------------------------------------------------------------------------------------
def test_registry_lists_validates_and_defaults():
    s = settings(summary_models="anthropic:claude-opus-5-5, Claude דרך Bedrock=bedrock:anthropic.claude-opus-5-5,"
                                "bedrock:amazon.nova-pro-v1:0,gemini:gemini-2.5-pro",
                 transcription_engines="whisper:ivrit-ai/whisper-large-v3-turbo-ct2,aws-transcribe:he-IL")
    r = ModelRegistry(s, summary_factory=lambda sp, _: sp, transcriber_factory=lambda sp, _: sp)
    opts = r.options()
    assert [o["id"] for o in opts["summary"]][2] == "bedrock:amazon.nova-pro-v1:0"  # ':' inside model id
    assert opts["summary"][1] == {"id": "bedrock:anthropic.claude-opus-5-5", "label": "Claude דרך Bedrock"}
    assert opts["summary"][3]["label"] == "Google Gemini · gemini-2.5-pro"
    assert r.resolve("summary", None) == "anthropic:claude-opus-5-5"
    assert r.resolve("summary", "gemini:gemini-2.5-pro") == "gemini:gemini-2.5-pro"
    assert r.resolve("summary", "bedrock:anthropic.claude-opus-5-5") == "bedrock:anthropic.claude-opus-5-5"
    with pytest.raises(ModelChoiceError):
        r.resolve("summary", "gemini:some-unapproved-model")
    assert r.summary_model("bedrock:amazon.nova-pro-v1:0") == ModelSpec("bedrock", "amazon.nova-pro-v1:0")
    assert r.summary_model("bedrock:anthropic.claude-opus-5-5").label == ""
    assert r.transcriber(None) is r.transcriber(None)  # instances cached (Whisper loads once)


def test_requester_choice_can_be_disabled():
    s = settings(summary_models="anthropic:a,gemini:b", allow_requester_model_choice=False)
    r = ModelRegistry(s, summary_factory=lambda sp, _: sp)
    assert r.resolve("summary", "gemini:b") == "anthropic:a"


def test_bad_config_fails_fast():
    with pytest.raises(ModelChoiceError):
        ModelRegistry(settings(summary_models="openai:gpt"))


# -- Claude: Claude API / Bedrock / Vertex ---------------------------------------------------------
def test_claude_api_request_uses_structured_output_and_server_fallbacks():
    import anthropic
    with Mock() as m:
        client = anthropic.Anthropic(api_key="k", base_url=m.url, max_retries=0)
        out = Summarizer(ClaudeJsonModel(client, "claude-opus-5-5", "high", server_fallbacks=True)).summarize(
            "[00:00:01] דנה: שלום", meeting_title="x", participants=["דנה"], meeting_date="2026-12-05")
    req = m.requests[0]
    assert out["action_items"][0]["owner"] == "דנה"
    assert req["path"].startswith("/v1/messages")
    assert req["body"]["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in req["headers"]["anthropic-beta"]
    assert req["body"]["output_config"]["format"]["schema"] == SUMMARY_SCHEMA
    assert "Hebrew" in req["body"]["system"]


def test_bedrock_claude_goes_through_mantle_with_client_side_fallback(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    import anthropic
    s = settings(summary_models="bedrock:anthropic.claude-opus-5-5", aws_region="eu-central-1")
    model = default_summary_factory(ModelSpec("bedrock", "anthropic.claude-opus-5-5"), s)
    assert isinstance(model, ClaudeJsonModel) and isinstance(model.client, anthropic.AnthropicBedrockMantle)
    assert not model.server_fallbacks  # not available on Bedrock
    with Mock() as m:
        model.client = model.client.with_options(base_url=m.url, max_retries=0)
        assert model.generate_json("sys", "user", SUMMARY_SCHEMA) == SUMMARY
    req = m.requests[0]
    assert req["body"]["model"] == "anthropic.claude-opus-5-5" and "fallbacks" not in req["body"]
    assert "AWS4-HMAC-SHA256" in req["headers"].get("Authorization", req["headers"].get("authorization", ""))


def test_vertex_claude_request():
    import anthropic
    with Mock() as m:
        client = anthropic.AnthropicVertex(project_id="org-proj", region="global", access_token="tok",
                                           base_url=m.url, max_retries=0)
        assert ClaudeJsonModel(client, "claude-opus-5-5").generate_json("sys", "u", SUMMARY_SCHEMA) == SUMMARY
    assert "claude-opus-5-5" in m.requests[0]["path"] and "fallbacks" not in m.requests[0]["body"]


# -- Bedrock (non-Claude models) via Converse ------------------------------------------------------------
def test_bedrock_converse_any_model_with_retry_on_bad_json():
    client = boto3.client("bedrock-runtime", region_name="us-east-1",
                          aws_access_key_id="a", aws_secret_access_key="b")
    stub = Stubber(client)

    def reply(text):
        return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}},
                "stopReason": "end_turn", "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
                "metrics": {"latencyMs": 1}}
    expected = {"modelId": "amazon.nova-pro-v1:0", "system": [{"text": "sys"}],
                "messages": None,
                "inferenceConfig": {"maxTokens": 8192, "temperature": 0.2}}
    from botocore.stub import ANY
    expected["messages"] = ANY
    stub.add_response("converse", reply("sorry, not json"), expected)
    stub.add_response("converse", reply("Here it is:\n```json\n" + json.dumps(SUMMARY) + "\n```"), expected)
    with stub:
        assert BedrockConverseJsonModel(client, "amazon.nova-pro-v1:0").generate_json("sys", "u", SUMMARY_SCHEMA) == SUMMARY


# -- Gemini ------------------------------------------------------------------------------------------------
def test_gemini_request_has_schema_and_system_instruction():
    from google import genai
    with Mock() as m:
        client = genai.Client(api_key="k", http_options={"base_url": m.url})
        assert GeminiJsonModel(client, "gemini-2.5-pro").generate_json("sys", "u", SUMMARY_SCHEMA) == SUMMARY
    body = m.requests[0]["body"]
    assert "gemini-2.5-pro:generateContent" in m.requests[0]["path"]
    gc = body["generationConfig"]
    assert gc["responseMimeType"] == "application/json" and gc["responseJsonSchema"]["required"][0] == "title"
    assert body["systemInstruction"]["parts"][0]["text"] == "sys"


def test_summary_normalized_when_model_omits_fields():
    class Loose:
        def generate_json(self, *a):
            return {"title": "t", "action_items": [{"task": "x"}], "topics": [{"bad": 1}]}
    out = Summarizer(Loose()).summarize("x", meeting_title="", participants=[], meeting_date="")
    assert out["action_items"] == [{"task": "x", "owner": "", "due": "", "notes": ""}]
    assert out["topics"] == [] and out["decisions"] == []


def test_extract_json():
    assert extract_json('text {"a": 1} text') == {"a": 1}
    with pytest.raises(ModelError):
        extract_json("no json")


# -- Amazon Transcribe ----------------------------------------------------------------------------------
class FakeS3:
    def __init__(self, result):
        self.result, self.uploaded, self.deleted = result, [], []

    def upload_file(self, path, bucket, key):
        self.uploaded.append((bucket, key))

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(json.dumps(self.result).encode())}

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)


def test_aws_transcribe_job_and_parsing(tmp_path):
    from botocore.stub import ANY
    result = {"results": {"items": [
        {"type": "pronunciation", "start_time": "0.5", "end_time": "0.9", "alternatives": [{"content": "שלום"}]},
        {"type": "punctuation", "alternatives": [{"content": ","}]},
        {"type": "pronunciation", "start_time": "1.0", "end_time": "1.4", "alternatives": [{"content": "כולם"}]}]}}
    client = boto3.client("transcribe", region_name="eu-central-1", aws_access_key_id="a", aws_secret_access_key="b")
    stub = Stubber(client)  # validates our parameters against the real AWS API model
    stub.add_response("start_transcription_job", {}, {
        "TranscriptionJobName": ANY, "LanguageCode": "he-IL", "MediaFormat": "flac",
        "Media": {"MediaFileUri": ANY}, "OutputBucketName": "org-bucket", "OutputKey": ANY})
    stub.add_response("get_transcription_job", {"TranscriptionJob": {"TranscriptionJobStatus": "IN_PROGRESS"}},
                      {"TranscriptionJobName": ANY})
    stub.add_response("get_transcription_job", {"TranscriptionJob": {"TranscriptionJobStatus": "COMPLETED"}},
                      {"TranscriptionJobName": ANY})
    stub.add_response("delete_transcription_job", {}, {"TranscriptionJobName": ANY})
    s3 = FakeS3(result)
    audio = tmp_path / "a.flac"
    audio.write_bytes(b"x")
    with stub:
        words = AwsTranscribeTranscriber(client, s3, "org-bucket", poll_seconds=0).transcribe(str(audio), "he")
    assert [(w.text, w.start) for w in words] == [("שלום,", 0.5), ("כולם", 1.0)]
    assert len(s3.deleted) == 2  # audio and transcript removed from S3


# -- Gemini transcription (chunked audio, offsets) ---------------------------------------------------------
def test_gemini_transcriber_chunks_and_offsets(tmp_path):
    audio = tmp_path / "a.flac"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=25",
                    "-ac", "1", "-ar", "16000", str(audio)], check=True)

    class Resp:
        def __init__(self, text):
            self.text = text

    class Models:
        def __init__(self):
            self.calls = 0

        def generate_content(self, model, contents, config):
            self.calls += 1
            assert contents[0].inline_data.mime_type == "audio/flac"
            return Resp(json.dumps({"segments": [{"start": 1.0, "end": 3.0, "text": "שלום לכולם",
                                                           "speaker": "Speaker 1"}]}))

    class Client:
        models = Models()

    words = GeminiTranscriber(Client(), "gemini-2.5-pro", chunk_seconds=10).transcribe(str(audio), "he")
    assert Client.models.calls == 3
    assert [round(w.start, 1) for w in words] == [1.0, 1.9, 11.0, 11.9, 21.0, 21.9]
    assert {w.speaker for w in words} == {"Speaker 1"}


def test_split_text_to_words():
    ws = split_text_to_words(0, 4, "ab cd")
    assert [(w.text, w.start, w.end) for w in ws] == [("ab", 0, 2.0), ("cd", 2.0, 4.0)]
