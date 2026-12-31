from __future__ import annotations

import unicodedata


def normalize_answer(text: str) -> str:
    """NFKD-decompose, drop combining marks, uppercase, keep only A-Z.
    Used for candidate answers and for a letters-only grounding check."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return "".join(ch for ch in stripped.upper() if "A" <= ch <= "Z")


def normalize_loose(text: str) -> str:
    """Lowercase, collapse whitespace. Used to check an evidence quote is a
    substring of the visible text, preserving word boundaries (unlike
    normalize_answer, which would erase them)."""
    return " ".join((text or "").split()).lower()
