"""The creator's quality rules live in prompts/creator/v1.md. These tests
pin each rule to its prompt section so an edit can't silently drop one."""
from __future__ import annotations

import json
import re
from pathlib import Path

from engine.creator.prompts import get_sections

SAMPLE = Path(__file__).resolve().parents[2] / "web" / "puzzles" / "sample.json"


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_rule1_clues_must_be_distinguishing():
    sections = get_sections()
    clue = _flat(sections["clue.system"])
    assert "DISTINGUISHING" in clue
    assert "only this answer fits" in clue
    assert '"Helped defeat Nottingham Forest" is NOT' in clue
    assert "never drop the detail that makes the clue fit only this answer" in _flat(sections["polish.system"])
    judge = _flat(sections["judge.system"])
    assert "unique_fit: does the clue contain a distinguishing detail so that ONLY this answer fits?" in judge


def test_rule2_extraction_prefers_globally_recognisable_answers():
    sections = get_sections()
    extract = _flat(sections["extract.system"])
    assert "Prefer answers a general reader anywhere would recognise" in extract
    assert "over UK-local or regional items" in extract
    assert "globally recognisable" in _flat(sections["extra.user"])


def test_rule3_breakfast_test_covers_answers_and_source_articles():
    sections = get_sections()
    extract = _flat(sections["extract.system"])
    assert "applies to the SOURCE ARTICLE as well as to the answer" in extract
    assert "Never take a candidate from an obituary" in extract
    assert "obituary" in _flat(sections["extra.user"])
    judge = _flat(sections["judge.system"])
    assert "Judge the clue, the answer AND the source article shown" in judge
    assert "obituary" in judge


def test_rule4_clue_length_and_house_style_examples_come_from_the_official_sample():
    sections = get_sections()
    clue = _flat(sections["clue.system"])
    assert "80 characters or fewer" in clue
    assert "80 characters or fewer" in _flat(sections["polish.system"])
    examples = re.findall(r'^- "(.+)"$', sections["clue.system"], flags=re.MULTILINE)
    sample_clues = {w["clue"] for w in json.loads(SAMPLE.read_text(encoding="utf-8"))["words"]}
    assert len(examples) >= 3
    assert all(example in sample_clues for example in examples)
    assert all(len(example) <= 80 for example in examples)
