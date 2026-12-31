"""Clue drafting and polishing: one creator_bulk call drafts all 8 clues,
failing clues are regenerated (max 2 tries total), then one creator_polish
call improves the whole set.
"""
from __future__ import annotations

import re
from typing import Callable

from engine.grid.clue_rules import clue_contains_answer

from .prompts import get_sections
from .strategy import Strategy

MAX_CLUE_LEN = 90
CHUNK_LEN = 4
OVERLAP_THRESHOLD = 0.7
MAX_DRAFT_TRIES = 2  # one initial creator_bulk call + at most one retry call

CLUES_SCHEMA = {
    "type": "object",
    "properties": {
        "clues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "clue": {"type": "string"}},
                "required": ["id", "clue"],
            },
        }
    },
    "required": ["clues"],
}


def _words_of(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _has_chunk_leak(answer: str, clue: str) -> bool:
    letters_only = re.sub(r"[^a-z]", "", clue.lower())
    answer_lower = answer.lower()
    return any(
        answer_lower[i : i + CHUNK_LEN] in letters_only
        for i in range(len(answer_lower) - CHUNK_LEN + 1)
    )


def validate_clue(answer: str, clue: str, title: str) -> list[str]:
    """Every rule check_puzzle.py and the spec require of a clue. Returns
    the list of violated rule names (empty means the clue is valid)."""
    if not clue or not clue.strip():
        return ["empty"]

    violations: list[str] = []
    if clue_contains_answer(answer, clue):
        violations.append("contains_answer")
    if _has_chunk_leak(answer, clue):
        violations.append("chunk_leak")
    if len(clue) > MAX_CLUE_LEN:
        violations.append("too_long")

    title_words = _words_of(title)
    if title_words:
        overlap = len(_words_of(clue) & title_words) / len(title_words)
        if overlap >= OVERLAP_THRESHOLD:
            violations.append("near_copy_of_title")

    return violations


def _build_words_block(words: list[dict]) -> str:
    lines = []
    for w in words:
        if w["group"] == "headline":
            # Title only: no body evidence is offered, so none can leak in.
            lines.append(
                f'- id={w["id"]} answer="{w["answer"]}" length={len(w["answer"])} '
                f'topic={w["topic"]} visibility=headline clue_from="title only" '
                f'article_title="{w["source_title"]}"'
            )
        else:
            lines.append(
                f'- id={w["id"]} answer="{w["answer"]}" length={len(w["answer"])} '
                f'topic={w["topic"]} visibility={w["group"]} '
                f'article_title="{w["source_title"]}" evidence="{w["evidence_quote"]}"'
            )
    return "\n".join(lines)


def _clue_system(strategy: Strategy, sections: dict[str, str]) -> str:
    return sections["clue.system"].format(
        directness=strategy.clues.directness,
        fill_in_blank_max=strategy.clues.fill_in_blank_max,
        wordplay_max=strategy.clues.wordplay_max,
        context_hint="yes" if strategy.clues.context_hint else "no",
        lessons="\n".join(f"- {lesson}" for lesson in strategy.lessons) or "(none yet)",
    )


def _parse_clue_map(data: object) -> dict[str, str]:
    if not isinstance(data, dict) or not isinstance(data.get("clues"), list):
        return {}
    out: dict[str, str] = {}
    for item in data["clues"]:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("clue"), str):
            out[item["id"]] = item["clue"]
    return out


def draft_clues(
    words: list[dict], strategy: Strategy, llm: Callable, seed: int, prompt_version: str
) -> tuple[dict[str, str], list]:
    """ONE creator_bulk call drafting all 8 clues. Returns {id: clue} and
    the raw llm results used, for LLM-call-count bookkeeping."""
    sections = get_sections()
    system = _clue_system(strategy, sections)
    user = sections["clue.user"].format(words=_build_words_block(words))
    result = llm(role="creator_bulk", system=system, user=user, schema=CLUES_SCHEMA, seed=seed, prompt_version=prompt_version)
    return _parse_clue_map(getattr(result, "data", None)), [result]


def redraft_clues(
    words: list[dict], strategy: Strategy, failing_ids: list[str], llm: Callable, seed: int, prompt_version: str
) -> tuple[dict[str, str], list]:
    """ONE creator_bulk call asking only for the clue ids that failed
    validation. Also used for the single post-judge regeneration."""
    sections = get_sections()
    failing_words = [w for w in words if w["id"] in failing_ids]
    system = _clue_system(strategy, sections)
    user = sections["clue_retry.user"].format(words=_build_words_block(failing_words))
    result = llm(role="creator_bulk", system=system, user=user, schema=CLUES_SCHEMA, seed=seed, prompt_version=prompt_version)
    return _parse_clue_map(getattr(result, "data", None)), [result]


def build_valid_clues(
    words: list[dict], strategy: Strategy, llm: Callable, seed: int, prompt_version: str
) -> tuple[dict[str, str], list, dict[str, list[str]]]:
    """Drafts clues, regenerating failing ones up to MAX_DRAFT_TRIES total
    creator_bulk calls. Returns (clue_map, llm_results, final_violations);
    final_violations lists any clue ids still failing after all tries."""
    titles = {w["id"]: w["source_title"] for w in words}
    answers = {w["id"]: w["answer"] for w in words}

    clue_map, llm_results = draft_clues(words, strategy, llm, seed, prompt_version)
    tries = 1
    while tries < MAX_DRAFT_TRIES:
        failing = [wid for wid in answers if validate_clue(answers[wid], clue_map.get(wid, ""), titles[wid])]
        if not failing:
            break
        new_map, new_results = redraft_clues(words, strategy, failing, llm, seed, prompt_version)
        clue_map.update(new_map)
        llm_results += new_results
        tries += 1

    final_violations = {wid: validate_clue(answers[wid], clue_map.get(wid, ""), titles[wid]) for wid in answers}
    return clue_map, llm_results, final_violations


def polish_clues(
    words: list[dict], clue_map: dict[str, str], strategy: Strategy, llm: Callable, seed: int, prompt_version: str
) -> tuple[dict[str, str], object]:
    """ONE creator_polish call improving all 8 clues together. Re-applies
    the same checks; a clue the polish breaks keeps its pre-polish draft."""
    sections = get_sections()
    titles = {w["id"]: w["source_title"] for w in words}
    answers = {w["id"]: w["answer"] for w in words}
    system = sections["polish.system"].format(
        directness=strategy.clues.directness,
        lessons="\n".join(f"- {lesson}" for lesson in strategy.lessons) or "(none yet)",
    )
    draft_lines = [f'- id={wid} answer="{answers[wid]}" clue="{clue_map.get(wid, "")}"' for wid in answers]
    user = sections["polish.user"].format(drafts="\n".join(draft_lines))
    result = llm(role="creator_polish", system=system, user=user, schema=CLUES_SCHEMA, seed=seed, prompt_version=prompt_version)
    polished = _parse_clue_map(getattr(result, "data", None))

    final = dict(clue_map)
    for wid in answers:
        candidate_clue = polished.get(wid)
        if candidate_clue and not validate_clue(answers[wid], candidate_clue, titles[wid]):
            final[wid] = candidate_clue
    return final, result
