"""A deterministic, scripted fake for the injected `llm` callable.

Signature matches the real one:
    llm(role="player", system, user, schema, seed, prompt_version) -> result
    result.data is parsed JSON (or None to simulate a malformed response);
    result.text is the raw text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_TRIAGE_ID_RE = re.compile(r"^-\s*(\S+)\s*\(length", re.MULTILINE)
_CLUE_LINE_RE = re.compile(r"^CLUE:\s*(.*)$", re.MULTILINE)


@dataclass
class FakeResult:
    data: Any
    text: str = ""


class ScriptedLLM:
    """Routes a triage call to `triage_scores` (by word id, parsed out of the
    clue-list lines) and a guess call to `guesses` (by clue text, parsed out
    of the "CLUE: ..." line) -- never needs to know internal word ids for
    guesses, matching what the real prompt actually conveys."""

    def __init__(
        self,
        guesses: dict[str, list[dict]] | None = None,
        triage_scores: dict[str, int] | None = None,
        default_triage_score: int = 1,
        raise_for_clues: set[str] | None = None,
        malformed_for_clues: set[str] | None = None,
    ):
        self.guesses = guesses or {}
        self.triage_scores = triage_scores or {}
        self.default_triage_score = default_triage_score
        self.raise_for_clues = raise_for_clues or set()
        self.malformed_for_clues = malformed_for_clues or set()
        self.calls: list[dict] = []

    def __call__(self, *, role, system, user, schema, seed, prompt_version) -> FakeResult:
        self.calls.append(
            {
                "role": role,
                "system": system,
                "user": user,
                "schema": schema,
                "seed": seed,
                "prompt_version": prompt_version,
            }
        )
        is_triage = isinstance(schema, dict) and "ratings" in schema.get("properties", {})
        if is_triage:
            return self._triage_response(user)
        return self._guess_response(user)

    def _triage_response(self, user: str) -> FakeResult:
        ids = _TRIAGE_ID_RE.findall(user)
        ratings = {wid: self.triage_scores.get(wid, self.default_triage_score) for wid in ids}
        return FakeResult(data={"ratings": ratings})

    def _guess_response(self, user: str) -> FakeResult:
        match = _CLUE_LINE_RE.search(user)
        clue = match.group(1).strip() if match else ""
        if clue in self.raise_for_clues:
            raise RuntimeError("simulated llm failure")
        if clue in self.malformed_for_clues:
            return FakeResult(data=None, text="not valid json")
        return FakeResult(data={"candidates": self.guesses.get(clue, [])})
