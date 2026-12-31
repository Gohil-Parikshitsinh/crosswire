from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from engine.creator.strategy import GridStrategy, load_strategy
from engine.news.models import Article, DayCorpus

NEWS_DATE = date(2026, 12, 30)

# Eight words, one article each, chosen so every visibility group has
# exactly the strategy_v0 default composition's count (4 headline, 1 each
# of body_sports/body_entertainment/body_current_affairs/stretch), and so
# the word set itself is known to be reliably and quickly solvable by
# solve_grid (verified empirically across many seeds) -- unlike an
# arbitrary set of 8 answers, which can easily have too little crossing
# overlap to interlock at all.
WORDS: dict[str, dict] = {
    "SINGER": dict(
        article="ent-1", topic="entertainment", group="headline",
        title="Singer adds five tour dates after sell-out",
        body="The sold-out run sparked excitement among fans everywhere.",
        quote="Singer adds five tour dates after sell-out",
    ),
    "WICKET": dict(
        article="sports-1", topic="sports", group="headline",
        title="Last-ball wicket seals one-run win",
        body="A dramatic finish capped off the day's play in style.",
        quote="Last-ball wicket seals one-run win",
    ),
    "ALBUM": dict(
        article="ent-2", topic="entertainment", group="headline",
        title="Band drops surprise 11-song album at midnight",
        body="Fans queued outside stores for hours to get a copy.",
        quote="Band drops surprise 11-song album at midnight",
    ),
    "LEAGUE": dict(
        article="sports-2", topic="sports", group="headline",
        title="City unveils new five-team league for next season",
        body="Organizers hope the format draws bigger crowds.",
        quote="City unveils new five-team league for next season",
    ),
    "MEDAL": dict(
        article="sports-3", topic="sports", group="body_sports",
        title="Teenage sprinter wins big race today",
        body="She took home the medal after a stunning final lap of the race.",
        quote="She took home the medal after a stunning final lap of the race.",
    ),
    "ACTOR": dict(
        article="ent-3", topic="entertainment", group="body_entertainment",
        title="Performer to make directing debut this year",
        body="The actor spoke about moving behind the camera for the first time.",
        quote="The actor spoke about moving behind the camera for the first time.",
    ),
    "RUPEE": dict(
        article="ca-1", topic="current_affairs", group="body_current_affairs",
        title="Regional markets stay calm overnight",
        body="Traders watched the rupee hold steady against the dollar through the session.",
        quote="Traders watched the rupee hold steady against the dollar through the session.",
    ),
    "MERGER": dict(
        article="other-1", topic="other", group="stretch",
        title="Local weather expected to stay mild this week",
        body="Industry watchers noted the merger talk between two firms continues quietly.",
        quote="Industry watchers noted the merger talk between two firms continues quietly.",
    ),
}


def make_article(id_: str, title: str, body: str, topic: str) -> Article:
    return Article(
        id=id_,
        title=title,
        url=f"https://example.com/{id_}",
        published_at_utc=datetime(2026, 12, 30, 6, tzinfo=timezone.utc),
        published_date_ist=NEWS_DATE,
        section_id=topic,
        topic=topic,
        subtopic="misc",
        tag_source="section",
        trail_text=title,
        body=body,
        word_count=len(body.split()),
    )


@pytest.fixture
def synthetic_corpus() -> DayCorpus:
    articles = [make_article(meta["article"], meta["title"], meta["body"], meta["topic"]) for meta in WORDS.values()]
    return DayCorpus(date=NEWS_DATE, articles=articles, corpus_sha256="0" * 64, fetched_at=datetime.now(timezone.utc))


def raw_candidates_payload(answers: list[str] | None = None) -> dict:
    """A creator_bulk extract-call response covering the given answers (all
    eight by default), each grounded in its own article."""
    answers = answers or list(WORDS)
    return {
        "candidates": [
            {
                "answer": answer,
                "display_form": answer.title(),
                "article_id": WORDS[answer]["article"],
                "evidence_quote": WORDS[answer]["quote"],
                "why_newsworthy": f"{answer} is central to today's story.",
                "answer_type": "key_term",
            }
            for answer in answers
        ]
    }


@pytest.fixture
def strategy():
    return load_strategy()


@pytest.fixture
def fast_strategy(strategy):
    """The default strategy, but with a smaller grid search budget: still
    enough restarts to reliably place this module's known-good 8-word set,
    but small enough that a pool too short to ever reach 8 words fails
    every rung of the fallback ladder quickly instead of each spending the
    full default restarts/time_budget."""
    return strategy.model_copy(update={"grid": GridStrategy(restarts=300, time_budget_s=3, beam=4)})
