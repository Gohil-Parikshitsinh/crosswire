"""Clue validation rules, matching tools/check_puzzle.py exactly."""
import re


def clue_contains_answer(answer: str, clue: str) -> bool:
    return answer.lower() in re.sub(r"[^a-z]", "", clue.lower())
