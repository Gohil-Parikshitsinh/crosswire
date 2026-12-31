"""Parses and validates a model's structured-output text against the
requested JSON schema. Native structured output (responseSchema / Groq's
strict json_schema) should already constrain the model, but we validate
again defensively since providers occasionally emit near-miss JSON.
"""
from __future__ import annotations

import json

import jsonschema

from engine.llm.errors import MalformedJSON


def parse_and_validate(text: str, schema: dict | None) -> dict | list | None:
    if schema is None:
        return None
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise MalformedJSON(f"response is not valid JSON: {exc}") from exc
    try:
        jsonschema.validate(data, schema)
    except jsonschema.ValidationError as exc:
        raise MalformedJSON(f"response does not match schema: {exc.message}") from exc
    return data
