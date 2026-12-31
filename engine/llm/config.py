"""Single place to edit which model backs each agent role.

Model ids were verified by listing models from each provider's API
(GET https://generativelanguage.googleapis.com/v1beta/models and
GET https://api.groq.com/openai/v1/models) on 2026-12-31. If a provider
renames or retires a model, update MODELS here only.
"""
from __future__ import annotations

from dataclasses import dataclass

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GROQ_API_BASE = "https://api.groq.com/openai/v1"

PT_TIMEZONE = "America/Los_Angeles"


@dataclass(frozen=True)
class ModelSpec:
    provider: str  # "gemini" | "groq"
    model_id: str
    rpm: int
    tpm: int | None
    rpd: int | None
    tpd: int | None = None  # tokens/day, when the provider caps it separately from rpd
    temperature: float | None = None  # None = omit (Gemini 3.x ignores/discourages it)
    supports_system_instruction: bool = True  # Gemma's chat template has no system role


# Verified exact model id strings (see module docstring).
MODELS: dict[str, ModelSpec] = {
    "gemini-3.1-flash-lite": ModelSpec(
        provider="gemini", model_id="gemini-3.1-flash-lite",
        rpm=15, tpm=250_000, rpd=500,
    ),
    "gemini-3.8-flash": ModelSpec(
        provider="gemini", model_id="gemini-3.8-flash",
        rpm=5, tpm=250_000, rpd=20,
    ),
    "gemini-4-hydrogen": ModelSpec(
        provider="gemini", model_id="gemini-4-hydrogen",
        rpm=5, tpm=250_000, rpd=20,
    ),
    "gemma-4-31b-it": ModelSpec(
        provider="gemini", model_id="gemma-4-31b-it",
        rpm=30, tpm=16_000, rpd=14_400, temperature=0.0,
        supports_system_instruction=False,
    ),
    "gemini-3.5-flash-lite": ModelSpec(
        provider="gemini", model_id="gemini-3.5-flash-lite",
        rpm=15, tpm=250_000, rpd=500,
    ),
    "openai/gpt-oss-120b": ModelSpec(
        provider="groq", model_id="openai/gpt-oss-120b",
        rpm=10, tpm=8_000, rpd=100, tpd=200_000, temperature=0.0,
    ),
}


@dataclass(frozen=True)
class RoleConfig:
    primary: str  # key into MODELS
    fallback: str | None = None  # key into MODELS, or None


ROLES: dict[str, RoleConfig] = {
    "creator_bulk": RoleConfig(primary="gemini-3.1-flash-lite"),
    "creator_polish": RoleConfig(primary="gemini-3.8-flash", fallback="gemini-4-hydrogen"),
    "reflection": RoleConfig(primary="gemini-3.8-flash", fallback="gemini-4-hydrogen"),
    "player": RoleConfig(primary="gemma-4-31b-it", fallback="gemini-3.5-flash-lite"),
    "judge": RoleConfig(primary="openai/gpt-oss-120b"),
}
