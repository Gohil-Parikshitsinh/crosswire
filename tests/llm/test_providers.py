"""Regression tests for provider-specific quirks found via live API probing:
- Gemini "thinking" models can emit extra reasoning parts (thought=true)
  that must be excluded from the returned text.
- Gemma's chat template has no system role; system text must be merged
  into the user turn instead of sent as system_instruction.
- Groq's strict json_schema mode requires additionalProperties: false on
  every object in the schema, which we inject without mutating the
  caller's schema (used for the cache key).
"""
import httpx

from engine.llm.config import MODELS
from engine.llm.providers import gemini, groq


def test_gemini_filters_out_thought_parts(monkeypatch):
    def fake_post(url, json=None, headers=None, timeout=None):
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "scratch reasoning...", "thought": True},
                                {"text": "final answer"},
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 5, "totalTokenCount": 10},
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    text, inp, out = gemini.generate(MODELS["gemini-3.8-flash"], "sys", "hi", None, 7)
    assert text == "final answer"
    assert inp == 5
    assert out == 5


def test_gemma_merges_system_into_user_turn_instead_of_system_instruction(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["body"] = json
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "ok"}]}}],
                "usageMetadata": {"promptTokenCount": 1, "totalTokenCount": 2},
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    gemini.generate(MODELS["gemma-4-31b-it"], "be nice", "say hi", None, 7)
    body = captured["body"]
    assert "system_instruction" not in body
    assert body["contents"][0]["parts"][0]["text"] == "be nice\n\nsay hi"


def test_gemini_key_travels_only_in_header_never_in_url_or_body(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-gemini-key")
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "ok"}]}}],
                "usageMetadata": {"promptTokenCount": 1, "totalTokenCount": 2},
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    gemini.generate(MODELS["gemini-3.1-flash-lite"], "sys", "hi", None, 7)

    assert "super-secret-gemini-key" not in captured["url"]
    assert "super-secret-gemini-key" not in str(captured["json"])
    assert captured["headers"]["x-goog-api-key"] == "super-secret-gemini-key"
    assert "key" not in captured["url"]  # no ?key=... query param either


def test_groq_key_travels_only_in_authorization_header_never_in_url_or_body(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "super-secret-groq-key")
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "{}"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    groq.generate(MODELS["openai/gpt-oss-120b"], "sys", "hi", None, 7)

    assert "super-secret-groq-key" not in captured["url"]
    assert "super-secret-groq-key" not in str(captured["json"])
    assert captured["headers"]["Authorization"] == "Bearer super-secret-groq-key"


def test_gemini_non_200_error_never_includes_the_api_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-gemini-key")

    def fake_post(url, json=None, headers=None, timeout=None):
        return httpx.Response(400, json={"error": {"message": "bad request"}})

    monkeypatch.setattr(httpx, "post", fake_post)
    try:
        gemini.generate(MODELS["gemini-3.1-flash-lite"], "sys", "hi", None, 7)
        assert False, "expected ProviderHTTPError"
    except Exception as exc:
        assert "super-secret-gemini-key" not in str(exc)


def test_groq_injects_additional_properties_false_without_mutating_caller_schema(monkeypatch):
    schema = {"type": "object", "properties": {"a": {"type": "object", "properties": {}}}}
    original = {"type": "object", "properties": {"a": {"type": "object", "properties": {}}}}
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["body"] = json
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "{}"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    groq.generate(MODELS["openai/gpt-oss-120b"], "sys", "hi", schema, 7)

    sent_schema = captured["body"]["response_format"]["json_schema"]["schema"]
    assert sent_schema["additionalProperties"] is False
    assert sent_schema["properties"]["a"]["additionalProperties"] is False
    assert schema == original  # caller's schema object must not be mutated
