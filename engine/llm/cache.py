"""Deterministic on-disk cache, keyed by a hash of every input that can
change the model's output. System/user prompt text is never stored here
(news articles must not be committed) -- only the key, model id, response
text/data, token counts and a timestamp.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

CACHE_DIR = Path(os.environ.get("CROSSWIRE_LLM_CACHE_DIR", "cache/llm"))


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def compute_key(
    provider: str,
    model: str,
    system: str,
    user: str,
    schema: dict | None,
    seed: int,
    params: dict,
    prompt_version: str,
) -> str:
    payload = {
        "provider": provider,
        "model": model,
        "system": system,
        "user": user,
        "schema": schema,
        "seed": seed,
        "params": params,
        "prompt_version": prompt_version,
    }
    digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return digest


def _path(key: str) -> Path:
    return CACHE_DIR / f"{key}.json"


def load(key: str) -> dict | None:
    """Returns the cached entry, or None on a cache miss -- including a
    corrupt or unreadable cache file, which is treated as a miss (the
    caller re-fetches live) rather than crashing the whole run."""
    path = _path(key)
    if not path.exists():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return None


def save(
    key: str,
    model: str,
    response_text: str,
    data: dict | list | None,
    tokens: dict,
) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "key": key,
        "model": model,
        "response_text": response_text,
        "data": data,
        "tokens": tokens,
        "created_at": time.time(),
    }
    path = _path(key)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(entry, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
