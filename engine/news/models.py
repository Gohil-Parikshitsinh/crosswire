from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class Article(BaseModel):
    id: str
    title: str
    url: str
    published_at_utc: datetime
    published_date_ist: date
    section_id: str
    topic: str
    subtopic: str
    tag_source: str
    trail_text: str
    body: str
    word_count: int


class DayCorpus(BaseModel):
    date: date
    articles: list[Article]
    corpus_sha256: str
    fetched_at: datetime
