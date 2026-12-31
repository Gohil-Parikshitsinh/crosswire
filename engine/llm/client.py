"""The only module any agent should import to call an LLM.

    from engine.llm.client import call_llm, wrap_untrusted, LLMResult, QuotaExhausted
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import httpx
from pydantic import BaseModel

from engine.llm import cache, providers
from engine.llm.config import MODELS, ROLES, ModelSpec
from engine.llm.errors import MalformedJSON, RateLimited, ServiceUnavailable
from engine.llm.rate_limiter import (
    DailyQuotaExceeded,
    estimate_tokens,
    get_rate_limiter,
    next_midnight_pt,
)
from engine.llm.validation import parse_and_validate

MAX_HTTP_RETRIES = 4
MAX_JSON_RETRIES = 2
USAGE_LOG_PATH = Path(os.environ.get("CROSSWIRE_USAGE_LOG", "outputs/usage_log.jsonl"))

_UNTRUSTED_TAG_RE = re.compile(r"</?untrusted_[A-Za-z0-9_]+>")


class LLMResult(BaseModel):
    text: str
    data: dict | list | None
    model: str
    cached: bool
    input_tokens: int
    output_tokens: int
    cache_key: str


class QuotaExhausted(Exception):
    def __init__(self, model: str, resets_at: datetime):
        self.model = model
        self.resets_at = resets_at
        super().__init__(f"{model} quota exhausted, resets at {resets_at.isoformat()}")


class ReplayCacheMiss(Exception):
    """Raised in CROSSWIRE_LLM_MODE=replay when no cached response exists."""

    def __init__(self, cache_key: str):
        self.cache_key = cache_key
        super().__init__(f"no cached response for key {cache_key} in replay mode")


class MalformedResponse(Exception):
    """Raised after exhausting JSON-validity retries."""


def wrap_untrusted(text: str, label: str = "article") -> str:
    """Delimits untrusted news text as data, stripping any pre-existing
    untrusted-tag markers so embedded text can't forge a closing tag and
    escape the delimiter."""
    cleaned = _UNTRUSTED_TAG_RE.sub("", text)
    return f"<untrusted_{label}>{cleaned}</untrusted_{label}>"


def _llm_mode() -> str:
    return os.environ.get("CROSSWIRE_LLM_MODE", "live")


def _log_usage(role: str, model: str, input_tokens: int, output_tokens: int, latency_s: float) -> None:
    USAGE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": time.time(),
        "role": role,
        "model": model,
        "cached": False,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "latency_s": latency_s,
    }
    with USAGE_LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")


def _call_live(
    spec: ModelSpec,
    key: str,
    system: str,
    user: str,
    schema: dict | None,
    seed: int,
    prompt_version: str,
    role: str,
) -> LLMResult:
    limiter = get_rate_limiter()
    estimated_tokens = estimate_tokens(system) + estimate_tokens(user)

    http_attempt = 0
    json_attempt = 0
    while True:
        limiter.ensure_daily_capacity(spec.model_id, spec.rpd, spec.tpd, estimated_tokens)
        limiter.throttle(spec.model_id, spec.rpm, spec.tpm, estimated_tokens)

        http_attempt += 1
        start = time.monotonic()
        try:
            result = providers.generate(spec, system, user, schema, seed)
        except (RateLimited, ServiceUnavailable, httpx.TimeoutException) as exc:
            # A raw network/read timeout (observed in practice: some
            # "thinking" models like gemini-3.8-flash routinely take
            # 50-90+ seconds) has no Retry-After header, same as a 503;
            # treat it exactly like one instead of failing on the first
            # slow response.
            if http_attempt >= MAX_HTTP_RETRIES:
                raise
            retry_after = getattr(exc, "retry_after", None)
            delay = retry_after if retry_after is not None else min(2 ** (http_attempt - 1), 16)
            time.sleep(delay)
            continue
        latency = time.monotonic() - start

        try:
            data = parse_and_validate(result.text, schema)
        except MalformedJSON:
            json_attempt += 1
            if json_attempt > MAX_JSON_RETRIES:
                raise MalformedResponse(
                    f"{spec.model_id} returned invalid JSON after {json_attempt} attempts"
                )
            continue

        limiter.record_usage(spec.model_id, result.input_tokens + result.output_tokens)
        cache.save(
            key,
            spec.model_id,
            result.text,
            data,
            {"input": result.input_tokens, "output": result.output_tokens},
        )
        _log_usage(role, spec.model_id, result.input_tokens, result.output_tokens, latency)
        return LLMResult(
            text=result.text,
            data=data,
            model=spec.model_id,
            cached=False,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cache_key=key,
        )


def call_llm(
    role: str,
    system: str,
    user: str,
    *,
    schema: dict | None = None,
    seed: int = 7,
    prompt_version: str = "",
) -> LLMResult:
    if role not in ROLES:
        raise ValueError(f"unknown role: {role!r}")
    role_cfg = ROLES[role]
    candidate_keys = [role_cfg.primary] + ([role_cfg.fallback] if role_cfg.fallback else [])
    mode = _llm_mode()

    last_error: DailyQuotaExceeded | ServiceUnavailable | httpx.TimeoutException | RateLimited | None = None
    for model_key in candidate_keys:
        spec = MODELS[model_key]
        params = {"temperature": spec.temperature} if spec.temperature is not None else {}
        key = cache.compute_key(spec.provider, spec.model_id, system, user, schema, seed, params, prompt_version)

        cached_entry = cache.load(key)
        if cached_entry is not None:
            tokens = cached_entry["tokens"]
            return LLMResult(
                text=cached_entry["response_text"],
                data=cached_entry["data"],
                model=cached_entry["model"],
                cached=True,
                input_tokens=tokens["input"],
                output_tokens=tokens["output"],
                cache_key=key,
            )

        if mode == "replay":
            raise ReplayCacheMiss(key)

        try:
            return _call_live(spec, key, system, user, schema, seed, prompt_version, role)
        except DailyQuotaExceeded as exc:
            last_error = exc
            continue
        except (ServiceUnavailable, httpx.TimeoutException, RateLimited) as exc:
            # A 503 storm, a persistent network/read timeout, or a 429
            # that outlasted every in-model retry (the provider itself is
            # down, unreachable, or genuinely out of per-minute headroom)
            # all move on to this role's fallback model, exactly like a
            # daily-quota exhaustion would.
            last_error = exc
            continue

    if isinstance(last_error, DailyQuotaExceeded):
        raise QuotaExhausted(model=last_error.model, resets_at=next_midnight_pt())
    if isinstance(last_error, (ServiceUnavailable, httpx.TimeoutException, RateLimited)):
        raise last_error
    raise QuotaExhausted(model=candidate_keys[-1], resets_at=next_midnight_pt())
