from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from engine.models import Puzzle
from engine.news.models import Article, DayCorpus

FIXTURE_PATH = Path(__file__).parent.parent / "fixtures" / "sample_puzzle.json"


def load_sample_puzzle_dict() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def puzzle_dict() -> dict:
    return load_sample_puzzle_dict()


@pytest.fixture
def puzzle(puzzle_dict) -> Puzzle:
    return Puzzle.model_validate(puzzle_dict)


def make_article(
    id_: str,
    title: str,
    body: str,
    topic: str,
    subtopic: str = "misc",
    word_count: int | None = None,
) -> Article:
    return Article(
        id=id_,
        title=title,
        url=f"https://example.com/{id_}",
        published_at_utc=datetime(2026, 12, 30, 6, tzinfo=timezone.utc),
        published_date_ist=date(2026, 12, 30),
        section_id=subtopic,
        topic=topic,
        subtopic=subtopic,
        tag_source="section",
        trail_text=title,
        body=body,
        word_count=word_count if word_count is not None else len(body.split()),
    )


@pytest.fixture
def corpus(puzzle: Puzzle) -> DayCorpus:
    """One article per puzzle word, titled with that word's own source
    title (which, by construction in the fixture, already contains the
    answer) so grounding on the title alone always works -- exactly what a
    persona sees for every article's headline, regardless of topic."""
    articles = []
    for w in puzzle.words:
        body = f"Full background on this story follows. {w.source.title}. More detail here."
        articles.append(make_article(f"{w.id.lower()}-article", w.source.title, body, w.topic))
    return DayCorpus(
        date=date(2026, 12, 30),
        articles=articles,
        corpus_sha256="0" * 64,
        fetched_at=datetime.now(timezone.utc),
    )


def correct_guess_script(puzzle: Puzzle) -> dict[str, list[dict]]:
    """A guesses script that answers every clue correctly, grounded in that
    word's own (already-answer-containing) source title."""
    return {w.clue: [{"answer": w.answer, "evidence_quote": w.source.title}] for w in puzzle.words}
