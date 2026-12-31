from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .llm_utils import resolve_llm
from .normalize import normalize_answer, normalize_loose
from .prompts import get_sections

MAX_CANDIDATES = 3

GUESS_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "maxItems": MAX_CANDIDATES,
            "items": {
                "type": "object",
                "properties": {
                    "answer": {"type": "string"},
                    "evidence_quote": {"type": "string"},
                },
                "required": ["answer", "evidence_quote"],
            },
        }
    },
    "required": ["candidates"],
}


@dataclass
class GuessResult:
    guess: str
    candidates_tried: list[dict] = field(default_factory=list)
    rejections: list[dict] = field(default_factory=list)
    llm_error: bool = False


def _build_guess_prompt(context_text: str, clue: str, pattern_str: str) -> tuple[str, str]:
    sections = get_sections()
    system = sections["guess.system"]
    user = sections["guess.user"].format(context=context_text, clue=clue, pattern=pattern_str)
    return system, user


def _is_grounded(norm_answer: str, evidence_quote: str, visible_text: str) -> bool:
    if not evidence_quote or not evidence_quote.strip():
        return False
    norm_quote = normalize_loose(evidence_quote)
    if not norm_quote or norm_quote not in normalize_loose(visible_text):
        return False
    return norm_answer in normalize_answer(visible_text)


def guess_word(
    clue: str,
    length: int,
    known_letters: dict[int, str],
    context_text: str,
    pattern_str: str,
    prompt_version: str,
    llm: Callable | None = None,
    seed: int = 0,
    closed_book: bool = False,
) -> GuessResult:
    """One LLM call for a single attempt. Asks for up to 3 candidates,
    grounded ONLY in the persona's own context (never answered in
    closed_book mode, which skips the grounding check entirely). Returns
    the first candidate that passes every check, or "" with recorded
    rejection reasons if none do."""
    llm = resolve_llm(llm)
    system, user = _build_guess_prompt(context_text, clue, pattern_str)

    try:
        result = llm(
            role="player",
            system=system,
            user=user,
            schema=GUESS_SCHEMA,
            seed=seed,
            prompt_version=prompt_version,
        )
        data = getattr(result, "data", None)
    except Exception:
        return GuessResult(guess="", rejections=[{"reason": "llm_error"}], llm_error=True)

    if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
        return GuessResult(guess="", rejections=[{"reason": "llm_error"}], llm_error=True)

    candidates_tried: list[dict] = []
    rejections: list[dict] = []

    for raw in data["candidates"][:MAX_CANDIDATES]:
        if not isinstance(raw, dict) or not isinstance(raw.get("answer"), str):
            rejections.append({"reason": "malformed_candidate"})
            continue

        raw_answer = raw["answer"]
        evidence_quote = raw.get("evidence_quote", "") or ""
        norm_answer = normalize_answer(raw_answer)
        candidates_tried.append(
            {"answer": raw_answer, "evidence_quote": evidence_quote, "normalized": norm_answer}
        )

        if len(norm_answer) != length:
            rejections.append({"answer": raw_answer, "reason": "wrong_length"})
            continue

        mismatch = any(
            pos - 1 < len(norm_answer) and norm_answer[pos - 1] != letter
            for pos, letter in known_letters.items()
        )
        if mismatch:
            rejections.append({"answer": raw_answer, "reason": "known_letter_mismatch"})
            continue

        if not closed_book and not _is_grounded(norm_answer, evidence_quote, context_text):
            rejections.append({"answer": raw_answer, "reason": "ungrounded"})
            continue

        return GuessResult(guess=norm_answer, candidates_tried=candidates_tried, rejections=rejections)

    return GuessResult(guess="", candidates_tried=candidates_tried, rejections=rejections)
