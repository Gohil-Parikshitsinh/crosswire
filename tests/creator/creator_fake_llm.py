"""A deterministic, scripted fake for the injected `llm` callable, matching
the real contract:
    llm(role=..., system, user, schema, seed, prompt_version) -> result
    result.data is parsed JSON (or None to simulate a malformed response);
    result.text is the raw text.

Clue and judge prompts always carry each word's id *and* its real answer
(the creator, unlike the player, is told the answer -- it has to be, to
write a clue for it), so this fake routes clue/polish/judge responses by
answer rather than needing to predict the solver's own id assignment.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_LINE_RE = re.compile(r'id=(\S+)\s+answer="([A-Z]+)"')


@dataclass
class FakeResult:
    data: Any
    text: str = ""


class ScriptedCreatorLLM:
    def __init__(
        self,
        extract_responses: list[dict] | None = None,
        clue_by_answer: dict[str, str] | None = None,
        redraft_clue_by_answer: dict[str, str] | None = None,
        polish_by_answer: dict[str, str] | None = None,
        judge_by_answer: dict[str, dict] | None = None,
        default_judge_verdict: dict | None = None,
    ):
        self.extract_queue = list(extract_responses or [])
        self.clue_by_answer = clue_by_answer or {}
        self.redraft_clue_by_answer = redraft_clue_by_answer or {}
        self.polish_by_answer = polish_by_answer or {}
        self.judge_by_answer = judge_by_answer or {}
        self.default_judge_verdict = default_judge_verdict or {
            "supported": True,
            "unique_fit": True,
            "leaks_answer": False,
            "breakfast_ok": True,
            "news_specific": True,
            "all_claims_supported": True,
            "solvable_from_title": True,
            "fairness": 4,
        }
        self.polish_calls = 0
        self.judge_calls = 0
        self.calls: list[dict] = []

    def _id_answer_pairs(self, user: str) -> list[tuple[str, str]]:
        return _LINE_RE.findall(user)

    def __call__(self, *, role, system, user, schema, seed, prompt_version) -> FakeResult:
        self.calls.append(
            {"role": role, "system": system, "user": user, "schema": schema, "seed": seed, "prompt_version": prompt_version}
        )
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}

        if role == "creator_bulk" and "candidates" in props:
            if not self.extract_queue:
                return FakeResult(data={"candidates": []})
            return FakeResult(data=self.extract_queue.pop(0))

        if role == "creator_bulk" and "clues" in props:
            pairs = self._id_answer_pairs(user)
            # clue_retry.user's distinctive wording marks a redraft call
            # (used both for build_valid_clues' own internal retry and
            # the single post-judge regeneration) -- tests that need a
            # redraft to answer differently from the initial draft (e.g.
            # to exercise a persistent post-judge failure) can set
            # redraft_clue_by_answer for just that path.
            is_redraft = "were rejected" in user
            clues = []
            for wid, answer in pairs:
                if is_redraft and answer in self.redraft_clue_by_answer:
                    clue = self.redraft_clue_by_answer[answer]
                else:
                    clue = self.clue_by_answer.get(answer, "")
                clues.append({"id": wid, "clue": clue})
            return FakeResult(data={"clues": clues})

        if role == "creator_polish":
            self.polish_calls += 1
            if self.polish_calls > 1:
                raise AssertionError("creator_polish called more than once per puzzle")
            pairs = self._id_answer_pairs(user)
            clues = [
                {"id": wid, "clue": self.polish_by_answer.get(answer, self.clue_by_answer.get(answer, ""))}
                for wid, answer in pairs
            ]
            return FakeResult(data={"clues": clues})

        if role == "judge":
            self.judge_calls += 1
            if self.judge_calls > 1:
                raise AssertionError("judge called more than once per puzzle")
            pairs = self._id_answer_pairs(user)
            words = []
            for wid, answer in pairs:
                verdict = dict(self.default_judge_verdict)
                verdict.update(self.judge_by_answer.get(answer, {}))
                verdict["id"] = wid
                words.append(verdict)
            return FakeResult(data={"words": words})

        raise AssertionError(f"unexpected llm call: role={role!r} schema={schema!r}")
