"""Whole-word matching on normalized tokens, shared by grounding (is the
answer a whole word of its source text?) and extraction (which words of the
day's headlines must a body-group candidate avoid?)."""
from __future__ import annotations

import re

from engine.player.normalize import normalize_answer

# A word token: a run of letters (any script; accents are folded away by
# normalize_answer), optionally joined by inner apostrophes ("O'Brien").
# Hyphens, spaces, digits and all other punctuation are token boundaries.
_TOKEN_RE = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")
_POSSESSIVE_RE = re.compile(r"['\u2019][sS]$")


def word_tokens(text: str) -> list[str]:
    """The text's words, each normalized to A-Z (possessive 's dropped, so
    "Rashford's" -> RASHFORD), in order."""
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(text or ""):
        norm = normalize_answer(_POSSESSIVE_RE.sub("", match.group(0)))
        if norm:
            tokens.append(norm)
    return tokens


def contains_whole_word(norm_answer: str, text: str) -> bool:
    """True iff the normalized answer equals one complete word of the text,
    or a run of consecutive complete words joined together (a multi-word
    name: "Al Jazeera" -> ALJAZEERA). A fragment of a word never matches:
    ALJAZEE is not in "Al Jazeera", TYRANNOS is not in "Tyrannosaurus",
    ZELENSKY is not in "Zelenskyy", LNER is not in "vulnerable"."""
    if not norm_answer:
        return False
    tokens = word_tokens(text)
    for start in range(len(tokens)):
        joined = ""
        for token in tokens[start:]:
            joined += token
            if joined == norm_answer:
                return True
            if len(joined) >= len(norm_answer) or not norm_answer.startswith(joined):
                break
    return False
