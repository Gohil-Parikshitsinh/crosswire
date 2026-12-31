"""The judge step: one independent LLM call (a different model family from
the creator's own) reviews the finished puzzle word-by-word, seeing only
that word's own article title, visible body, clue and answer.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Callable

from engine.news.corpus import is_obituary

from .clues import validate_clue
from .prompts import get_sections

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "words": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "supported": {"type": "boolean"},
                    "unique_fit": {"type": "boolean"},
                    "leaks_answer": {"type": "boolean"},
                    "breakfast_ok": {"type": "boolean"},
                    "news_specific": {"type": "boolean"},
                    "all_claims_supported": {"type": "boolean"},
                    "solvable_from_title": {"type": "boolean"},
                    "fairness": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                "required": [
                    "id", "supported", "unique_fit", "leaks_answer", "breakfast_ok",
                    "news_specific", "all_claims_supported", "solvable_from_title", "fairness",
                ],
            },
        }
    },
    "required": ["words"],
}

MIN_FAIRNESS = 2


@dataclass(frozen=True)
class JudgeVerdict:
    word_id: str
    supported: bool
    unique_fit: bool
    leaks_answer: bool
    breakfast_ok: bool
    news_specific: bool
    all_claims_supported: bool
    fairness: int
    # Only meaningful for headline words (judge_puzzle forces it True for
    # every other word); a headline word whose clue needs anything beyond
    # its own title is unsolvable for the personas who only see titles.
    solvable_from_title: bool = True

    @property
    def passed(self) -> bool:
        return (
            self.supported
            and self.unique_fit
            and not self.leaks_answer
            and self.breakfast_ok
            and self.news_specific
            and self.all_claims_supported
            and self.solvable_from_title
            and self.fairness >= MIN_FAIRNESS
        )

    def to_dict(self) -> dict:
        return {
            "word_id": self.word_id,
            "supported": self.supported,
            "unique_fit": self.unique_fit,
            "leaks_answer": self.leaks_answer,
            "breakfast_ok": self.breakfast_ok,
            "news_specific": self.news_specific,
            "all_claims_supported": self.all_claims_supported,
            "solvable_from_title": self.solvable_from_title,
            "fairness": self.fairness,
            "passed": self.passed,
        }


def _fail_closed(word_id: str) -> JudgeVerdict:
    return JudgeVerdict(
        word_id, supported=False, unique_fit=False, leaks_answer=True, breakfast_ok=False,
        news_specific=False, all_claims_supported=False, fairness=0, solvable_from_title=False,
    )


def _build_judge_block(words: list[dict], clue_map: dict[str, str]) -> str:
    lines = []
    for w in words:
        if w.get("group") == "headline":
            # Exactly what a title-only reader sees: no body at all.
            lines.append(
                f'- id={w["id"]} answer="{w["answer"]}" visibility="headline" '
                f'article_title="{w["source_title"]}" clue="{clue_map.get(w["id"], "")}"'
            )
        else:
            lines.append(
                f'- id={w["id"]} answer="{w["answer"]}" visibility="{w.get("group", "")}" '
                f'article_title="{w["source_title"]}" visible_body="{w["visible_body"]}" '
                f'clue="{clue_map.get(w["id"], "")}"'
            )
    return "\n".join(lines)


def _parse_verdicts(data: object) -> dict[str, JudgeVerdict]:
    if not isinstance(data, dict) or not isinstance(data.get("words"), list):
        return {}
    out: dict[str, JudgeVerdict] = {}
    for item in data["words"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        try:
            out[item["id"]] = JudgeVerdict(
                word_id=item["id"],
                supported=bool(item.get("supported", False)),
                unique_fit=bool(item.get("unique_fit", False)),
                leaks_answer=bool(item.get("leaks_answer", True)),
                breakfast_ok=bool(item.get("breakfast_ok", False)),
                news_specific=bool(item.get("news_specific", False)),
                all_claims_supported=bool(item.get("all_claims_supported", False)),
                fairness=int(item.get("fairness", 0)),
                solvable_from_title=bool(item.get("solvable_from_title", False)),
            )
        except (TypeError, ValueError):
            continue
    return out


def judge_puzzle(
    words: list[dict], clue_map: dict[str, str], llm: Callable, seed: int, prompt_version: str
) -> tuple[dict[str, JudgeVerdict], object]:
    """ONE "judge" call for the whole puzzle. Shows ONLY each word's own
    article title, visible body window, clue and answer -- no source url,
    no other words' context. A word missing from the response, or
    malformed, fails closed."""
    sections = get_sections()
    system = sections["judge.system"]
    user = sections["judge.user"].format(words=_build_judge_block(words, clue_map))
    result = llm(role="judge", system=system, user=user, schema=JUDGE_SCHEMA, seed=seed, prompt_version=prompt_version)
    verdicts = _parse_verdicts(getattr(result, "data", None))
    for w in words:
        if w["id"] not in verdicts:
            verdicts[w["id"]] = _fail_closed(w["id"])
        elif w.get("group") != "headline":
            # solvable_from_title only applies to headline words; a
            # missing or stray false on any other word must not fail it.
            verdicts[w["id"]] = dataclasses.replace(verdicts[w["id"]], solvable_from_title=True)
        if is_obituary(w.get("source_url", ""), w.get("source_title", "")):
            # Code-side breakfast test: a word sourced from an obituary
            # never passes, whatever the judge model said.
            verdicts[w["id"]] = dataclasses.replace(verdicts[w["id"]], breakfast_ok=False)
    return verdicts, result


def recheck_clue_locally(answer: str, clue: str, title: str) -> bool:
    """Code-only re-check for the single regeneration allowed after a judge
    failure, since the judge itself may be called at most once per puzzle.
    Checks only the structural clue rules (does not re-run the judge's own
    semantic checks)."""
    return not validate_clue(answer, clue, title)
