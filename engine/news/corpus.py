from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import tagger
from .fetch_guardian import GuardianClient
from .models import Article, DayCorpus

IST = ZoneInfo("Asia/Kolkata")

CORPUS_CACHE_DIR = Path("cache/news/corpus")
CORPUS_INDEX_DIR = Path("outputs/corpus_index")

MIN_WORD_COUNT = 200
# Sections never used for puzzles: opinion, puzzles/promotions, and
# australia-news (Guardian Australia's local news: places and people the
# personas -- and the puzzle's readers -- mostly can't be expected to know).
EXCLUDED_SECTIONS = {
    "commentisfree", "crosswords", "thefilter", "thefilter-us", "puzzles", "membership",
    "australia-news",
}

# Obituaries fail the breakfast test however harmless the answer: the
# Guardian files them under the dead person's field (film, books, music,
# artanddesign, ...), not a section of their own, so they are recognised by
# their URL slug ("...-obituary"), their headline, or the tone/obituaries tag.
OBITUARY_TAG = "tone/obituaries"


def is_obituary(article_id_or_url: str, title: str = "", tag_ids: tuple[str, ...] | list[str] = ()) -> bool:
    slug = (article_id_or_url or "").rstrip("/").rsplit("/", 1)[-1].lower()
    if "obituary" in slug or "obituaries" in slug:
        return True
    if "obituary" in (title or "").lower():
        return True
    return OBITUARY_TAG in tag_ids


_WHITESPACE_RE = re.compile(r"\s+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def clean_text(text: str) -> str:
    """Strip any markup and collapse whitespace, keeping the full text."""
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def truncate_words(text: str, n: int) -> str:
    words = text.split()
    if len(words) <= n:
        return text
    return " ".join(words[:n])


def _to_ist(web_publication_date: str) -> tuple[datetime, date]:
    utc_dt = datetime.fromisoformat(web_publication_date.replace("Z", "+00:00"))
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=timezone.utc)
    ist_dt = utc_dt.astimezone(IST)
    return utc_dt, ist_dt.date()


def _parse_item(item: dict) -> Article | None:
    if item.get("type") != "article":
        return None
    section_id = item.get("sectionId", "")
    if section_id in EXCLUDED_SECTIONS:
        return None
    fields = item.get("fields") or {}
    tag_ids = [t.get("id", "") for t in item.get("tags") or [] if isinstance(t, dict)]
    if is_obituary(item.get("id", ""), fields.get("headline") or item.get("webTitle", ""), tag_ids):
        return None

    pub_date_str = item.get("webPublicationDate")
    if not pub_date_str:
        return None
    utc_dt, ist_date = _to_ist(pub_date_str)

    body = clean_text(fields.get("bodyText") or "")
    word_count_raw = fields.get("wordcount")
    word_count = int(word_count_raw) if word_count_raw not in (None, "") else len(body.split())
    if word_count < MIN_WORD_COUNT:
        return None

    title = fields.get("headline") or item.get("webTitle", "")
    trail = clean_text(fields.get("trailText") or "")
    topic, subtopic, tag_source = tagger.classify(section_id, item.get("tags"))

    return Article(
        id=item["id"],
        title=title,
        url=item["webUrl"],
        published_at_utc=utc_dt,
        published_date_ist=ist_date,
        section_id=section_id,
        topic=topic,
        subtopic=subtopic,
        tag_source=tag_source,
        trail_text=trail,
        body=body,
        word_count=word_count,
    )


def _corpus_hash(articles: list[Article]) -> str:
    h = hashlib.sha256()
    for a in articles:
        h.update(a.id.encode("utf-8"))
        h.update(b"\x00")
        h.update(a.title.encode("utf-8"))
        h.update(b"\x00")
        h.update(a.body.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def parse_results_for_day(pages: list[dict], target_date: date) -> list[Article]:
    """Parse raw Guardian result pages into Articles belonging to target_date
    (IST), applying all filters and de-duplicating by id."""
    seen_ids: set[str] = set()
    articles: list[Article] = []
    for page in pages:
        for item in page["response"].get("results", []):
            article = _parse_item(item)
            if article is None:
                continue
            if article.published_date_ist != target_date:
                continue
            if article.id in seen_ids:
                continue
            seen_ids.add(article.id)
            articles.append(article)

    articles.sort(key=lambda a: a.id)
    return articles


def build_day(target_date: date, client: GuardianClient, refresh: bool = False) -> DayCorpus:
    pages = client.fetch_day_pages(target_date, refresh=refresh)
    articles = parse_results_for_day(pages, target_date)

    corpus = DayCorpus(
        date=target_date,
        articles=articles,
        corpus_sha256=_corpus_hash(articles),
        fetched_at=datetime.now(timezone.utc),
    )
    save_full_corpus(corpus)
    save_corpus_index(corpus)
    return corpus


def save_full_corpus(corpus: DayCorpus, cache_dir: Path = CORPUS_CACHE_DIR) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{corpus.date.isoformat()}.json"
    path.write_text(corpus.model_dump_json(indent=2), encoding="utf-8")
    return path


def save_corpus_index(corpus: DayCorpus, index_dir: Path = CORPUS_INDEX_DIR) -> Path:
    """Save the committed, license-safe metadata-only index: no article body
    or trail text, only id/title/url/date/topic/subtopic/word_count."""
    index_dir.mkdir(parents=True, exist_ok=True)
    path = index_dir / f"{corpus.date.isoformat()}.json"
    index = {
        "date": corpus.date.isoformat(),
        "corpus_sha256": corpus.corpus_sha256,
        "fetched_at": corpus.fetched_at.isoformat(),
        "articles": [
            {
                "id": a.id,
                "title": a.title,
                "url": a.url,
                "date": a.published_date_ist.isoformat(),
                "topic": a.topic,
                "subtopic": a.subtopic,
                "word_count": a.word_count,
            }
            for a in corpus.articles
        ],
    }
    path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
