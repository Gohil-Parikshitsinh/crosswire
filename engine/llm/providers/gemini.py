"""Direct REST calls to the Gemini API (used for both Gemini and Gemma
models -- Gemma is served from the same generativelanguage.googleapis.com
endpoint). Uses httpx (already a project dependency) instead of the
google-genai SDK: that SDK currently pulls in a conflicting pydantic pin
and an extra transport dependency in this environment, and raw HTTP is
simpler to mock in tests (see tests/llm/).
"""
from __future__ import annotations

import os

import httpx

from engine.llm.config import GEMINI_API_BASE, ModelSpec
from engine.llm.errors import ProviderHTTPError, RateLimited, ServiceUnavailable

API_KEY_ENV = "GEMINI_API_KEY"


def _headers() -> dict:
    return {"x-goog-api-key": os.environ[API_KEY_ENV], "Content-Type": "application/json"}


def _extract_text(payload: dict) -> str:
    candidates = payload.get("candidates") or []
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts", [])
    # Gemini/Gemma "thinking" models can emit extra parts with thought=True
    # (reasoning scratch text) ahead of the real answer part; only the
    # non-thought parts are the actual response.
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def generate(
    spec: ModelSpec,
    system: str,
    user: str,
    schema: dict | None,
    seed: int,
    timeout: float = 120.0,
) -> tuple[str, int, int]:
    generation_config: dict = {"seed": seed}
    if spec.temperature is not None:
        generation_config["temperature"] = spec.temperature
    if schema is not None:
        generation_config["responseMimeType"] = "application/json"
        generation_config["responseSchema"] = schema

    if spec.supports_system_instruction:
        system_instruction = {"parts": [{"text": system}]} if system else None
        user_text = user
    else:
        # Gemma's chat template has no system role; simulate one by
        # prepending it to the user turn instead.
        system_instruction = None
        user_text = f"{system}\n\n{user}" if system else user

    body: dict = {
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": generation_config,
    }
    if system_instruction is not None:
        body["system_instruction"] = system_instruction

    url = f"{GEMINI_API_BASE}/models/{spec.model_id}:generateContent"
    resp = httpx.post(url, json=body, headers=_headers(), timeout=timeout)

    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        raise RateLimited(float(retry_after) if retry_after else None)
    if resp.status_code == 503:
        raise ServiceUnavailable()
    if resp.status_code != 200:
        raise ProviderHTTPError(resp.status_code, "gemini")

    payload = resp.json()
    text = _extract_text(payload)
    usage = payload.get("usageMetadata", {})
    input_tokens = usage.get("promptTokenCount", 0)
    total_tokens = usage.get("totalTokenCount")
    if total_tokens is not None:
        output_tokens = max(0, total_tokens - input_tokens)
    else:
        output_tokens = usage.get("candidatesTokenCount", 0)
    return text, input_tokens, output_tokens


def list_models(timeout: float = 30.0) -> list[str]:
    url = f"{GEMINI_API_BASE}/models"
    resp = httpx.get(url, headers=_headers(), params={"pageSize": 200}, timeout=timeout)
    resp.raise_for_status()
    return [m["name"].removeprefix("models/") for m in resp.json().get("models", [])]
