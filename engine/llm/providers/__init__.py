"""Dispatches a generation call to the right provider module."""
from __future__ import annotations

from engine.llm.config import ModelSpec
from engine.llm.providers import gemini, groq


class ProviderResult:
    __slots__ = ("text", "input_tokens", "output_tokens")

    def __init__(self, text: str, input_tokens: int, output_tokens: int):
        self.text = text
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


def generate(
    spec: ModelSpec,
    system: str,
    user: str,
    schema: dict | None,
    seed: int,
    timeout: float = 120.0,
) -> ProviderResult:
    if spec.provider == "gemini":
        text, inp, out = gemini.generate(spec, system, user, schema, seed, timeout)
    elif spec.provider == "groq":
        text, inp, out = groq.generate(spec, system, user, schema, seed, timeout)
    else:
        raise ValueError(f"unknown provider: {spec.provider}")
    return ProviderResult(text, inp, out)
