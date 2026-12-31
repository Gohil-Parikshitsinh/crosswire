"""Groq's OpenAI-compatible chat completions endpoint, called via httpx."""
from __future__ import annotations

import copy
import os

import httpx

from engine.llm.config import GROQ_API_BASE, ModelSpec
from engine.llm.errors import ProviderHTTPError, RateLimited, ServiceUnavailable

API_KEY_ENV = "GROQ_API_KEY"


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {os.environ[API_KEY_ENV]}",
        "Content-Type": "application/json",
    }


def _strict_schema(schema: dict) -> dict:
    """Groq's strict json_schema mode requires additionalProperties: false
    on every object in the schema. Returns a deep copy; the caller's
    original schema (used for the cache key) is left untouched."""
    node = copy.deepcopy(schema)

    def _walk(n):
        if isinstance(n, dict):
            if n.get("type") == "object":
                n.setdefault("additionalProperties", False)
            for v in n.values():
                _walk(v)
        elif isinstance(n, list):
            for v in n:
                _walk(v)

    _walk(node)
    return node


def generate(
    spec: ModelSpec,
    system: str,
    user: str,
    schema: dict | None,
    seed: int,
    timeout: float = 120.0,
) -> tuple[str, int, int]:
    body: dict = {
        "model": spec.model_id,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "seed": seed,
    }
    if spec.temperature is not None:
        body["temperature"] = spec.temperature
    if schema is not None:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "response", "schema": _strict_schema(schema), "strict": True},
        }

    url = f"{GROQ_API_BASE}/chat/completions"
    resp = httpx.post(url, json=body, headers=_headers(), timeout=timeout)

    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        raise RateLimited(float(retry_after) if retry_after else None)
    if resp.status_code == 503:
        raise ServiceUnavailable()
    if resp.status_code != 200:
        raise ProviderHTTPError(resp.status_code, "groq")

    payload = resp.json()
    text = payload["choices"][0]["message"]["content"] or ""
    usage = payload.get("usage", {})
    return text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)


def list_models(timeout: float = 30.0) -> list[str]:
    url = f"{GROQ_API_BASE}/models"
    resp = httpx.get(url, headers=_headers(), timeout=timeout)
    resp.raise_for_status()
    return [m["id"] for m in resp.json().get("data", [])]
