"""Live smoke test: one tiny structured-output call per model, except
Gemini 3.8 Flash and Hydrogen, whose daily quota is only 20 requests --
for those two we only confirm the model id is still listed by the API.

This talks to the providers directly (bypassing the cache/rate-limiter/
role-fallback machinery in client.py, which is already covered by the
mocked tests in tests/llm/) so every run is a real, fresh network call.

Run from the repo root:
    python -m engine.llm.smoke

Note on placement: the brief's workflow step named this tools/llm_smoke.py,
but this session's edit scope is limited to engine/llm/**, tests/llm/**,
cache/llm/.gitkeep and pyproject.toml/.env.example -- tools/ is out of
scope, so the script lives here instead. See the final report.
"""
from __future__ import annotations

import time

from engine.llm.config import MODELS
from engine.llm.providers import gemini as gemini_provider
from engine.llm.providers import generate as provider_generate
from engine.llm.validation import parse_and_validate

TINY_SCHEMA = {
    "type": "object",
    "properties": {"ack": {"type": "string"}},
    "required": ["ack"],
}

LIST_ONLY = {"gemini-3.8-flash", "gemini-4-hydrogen"}


def _check_listed(model_keys: set[str]) -> list[dict]:
    try:
        listed = set(gemini_provider.list_models())
        list_error = None
    except Exception as exc:  # live network path
        listed = set()
        list_error = f"{type(exc).__name__}: {exc}"

    rows = []
    for key in model_keys:
        spec = MODELS[key]
        ok = list_error is None and spec.model_id in listed
        note = "listed only (quota saved)" if list_error is None else f"list call failed: {list_error}"
        rows.append({"model": spec.model_id, "ok": ok, "latency": None, "tokens": None, "note": note})
    return rows


def _tiny_live_call(key: str) -> dict:
    spec = MODELS[key]
    start = time.monotonic()
    try:
        result = provider_generate(
            spec,
            system="Reply only with JSON.",
            user="Acknowledge with a one-word 'ack' field set to 'ok'.",
            schema=TINY_SCHEMA,
            seed=7,
        )
        latency = time.monotonic() - start
        data = parse_and_validate(result.text, TINY_SCHEMA)
        return {
            "model": spec.model_id,
            "ok": bool(data),
            "latency": latency,
            "tokens": result.input_tokens + result.output_tokens,
            "note": "",
        }
    except Exception as exc:  # live network path
        latency = time.monotonic() - start
        return {
            "model": spec.model_id,
            "ok": False,
            "latency": latency,
            "tokens": None,
            "note": f"{type(exc).__name__}: {exc}",
        }


def main() -> int:
    rows = _check_listed(LIST_ONLY)
    for key in MODELS:
        if key in LIST_ONLY:
            continue
        rows.append(_tiny_live_call(key))

    col = "{:<24} {:<6} {:<10} {:<8} {}"
    print(col.format("model", "ok", "latency_s", "tokens", "note"))
    print("-" * 70)
    all_ok = True
    for r in rows:
        all_ok = all_ok and r["ok"]
        latency = f"{r['latency']:.2f}" if r["latency"] is not None else "-"
        tokens = str(r["tokens"]) if r["tokens"] is not None else "-"
        print(col.format(r["model"], str(r["ok"]), latency, tokens, r["note"]))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
