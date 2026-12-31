import json

import pytest

from engine.llm import cache, client, rate_limiter


class FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, headers: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def gemini_ok_response(text: str, input_tokens: int = 10, output_tokens: int = 5) -> FakeResponse:
    return FakeResponse(
        200,
        {
            "candidates": [{"content": {"parts": [{"text": text}]}}],
            "usageMetadata": {
                "promptTokenCount": input_tokens,
                "candidatesTokenCount": output_tokens,
                "totalTokenCount": input_tokens + output_tokens,
            },
        },
    )


def groq_ok_response(text: str, input_tokens: int = 10, output_tokens: int = 5) -> FakeResponse:
    return FakeResponse(
        200,
        {
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": input_tokens, "completion_tokens": output_tokens},
        },
    )


@pytest.fixture(autouse=True)
def isolated_llm_env(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("CROSSWIRE_LLM_MODE", "live")

    cache_dir = tmp_path / "cache_llm"
    usage_dir = cache_dir / "usage"
    monkeypatch.setattr(cache, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(rate_limiter, "USAGE_DIR", usage_dir)
    rate_limiter.reset_rate_limiter()

    usage_log = tmp_path / "usage_log.jsonl"
    monkeypatch.setattr(client, "USAGE_LOG_PATH", usage_log)

    # Tests must never sleep for real.
    monkeypatch.setattr("time.sleep", lambda *_: None)

    yield cache_dir, usage_log
    rate_limiter.reset_rate_limiter()


def read_jsonl(path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
