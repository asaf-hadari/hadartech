"""Text models that return JSON for a given schema – one class per API family.

Every class has   generate_json(system, user, schema) -> dict
"""
from __future__ import annotations

import json
import re
from typing import Any


class ModelError(RuntimeError):
    pass


def extract_json(text: str) -> dict:
    """Parse a JSON object from model text (tolerates ```json fences / text around it)."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ModelError("model did not return JSON")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError as e:
        raise ModelError(f"invalid JSON from model: {e}") from e


class ClaudeJsonModel:
    """Claude through any Anthropic SDK client: Claude API, Amazon Bedrock (Mantle) or Vertex AI.

    server_fallbacks: the Claude API's server-side refusal fallback. On Bedrock/Vertex it does not
    exist; there the client is built with the SDK's BetaRefusalFallbackMiddleware instead.
    """

    def __init__(self, client: Any, model: str, effort: str = "high", server_fallbacks: bool = False,
                 max_tokens: int = 32000):
        self.client, self.model, self.effort = client, model, effort
        self.server_fallbacks, self.max_tokens = server_fallbacks, max_tokens

    def generate_json(self, system: str, user: str, schema: dict) -> dict:
        kwargs: dict[str, Any] = dict(
            model=self.model, max_tokens=self.max_tokens, system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
        )
        if self.server_fallbacks:
            kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        # Streaming: long transcripts in, long summaries out.
        with self.client.beta.messages.stream(**kwargs) as stream:
            message = stream.get_final_message()
        if message.stop_reason == "refusal":
            raise ModelError("the model declined to summarize this transcript")
        if message.stop_reason == "max_tokens":
            raise ModelError("summary was cut off (max_tokens)")
        text = next((b.text for b in message.content if b.type == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ModelError(f"invalid JSON from model: {e}") from e


class BedrockConverseJsonModel:
    """Any other Amazon Bedrock model (Amazon Nova, Llama, Mistral, …) via the Converse API."""

    def __init__(self, client: Any, model: str, max_tokens: int = 8192):
        self.client, self.model, self.max_tokens = client, model, max_tokens

    def generate_json(self, system: str, user: str, schema: dict) -> dict:
        prompt = (f"{user}\n\nReturn ONLY one JSON object (no other text) that matches this JSON Schema:\n"
                  f"{json.dumps(schema, ensure_ascii=False)}")
        last_error: Exception | None = None
        for _ in range(2):  # one retry if the JSON is malformed
            resp = self.client.converse(
                modelId=self.model, system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": self.max_tokens, "temperature": 0.2})
            if resp.get("stopReason") == "content_filtered":
                raise ModelError("the model's content filter blocked the response")
            text = "".join(c.get("text", "") for c in resp["output"]["message"]["content"])
            try:
                return extract_json(text)
            except ModelError as e:
                last_error = e
        raise ModelError(str(last_error))


class GeminiJsonModel:
    """Google Gemini – Vertex AI (enterprise, the organization's GCP project) or Gemini API key."""

    def __init__(self, client: Any, model: str, max_tokens: int = 32768):
        self.client, self.model, self.max_tokens = client, model, max_tokens

    def generate_json(self, system: str, user: str, schema: dict) -> dict:
        from google.genai import types

        resp = self.client.models.generate_content(
            model=self.model, contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system, response_mime_type="application/json",
                response_json_schema=schema, max_output_tokens=self.max_tokens))
        if not resp.text:
            reason = resp.candidates[0].finish_reason if resp.candidates else "blocked"
            raise ModelError(f"Gemini returned no text ({reason})")
        return extract_json(resp.text)
