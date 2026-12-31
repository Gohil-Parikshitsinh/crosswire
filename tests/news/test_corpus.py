from datetime import date

import pytest

from engine.news import corpus, tagger
from engine.news.models import DayCorpus


def make_item(
    id_="world/2026/dec/24/some-story",
    type_="article",
    section_id="world",
    web_publication_date="2026-12-24T12:00:00Z",
    headline="Some headline",
    trail="Some <strong>trail</strong> text",
    body_text=None,
    wordcount="250",
    tags=None,
):
    if body_text is None:
        body_text = " ".join(["word"] * 250)
    return {
        "id": id_,
        "type": type_,
        "sectionId": section_id,
        "webPublicationDate": web_publication_date,
        "webTitle": headline,
        "webUrl": f"https://www.theguardian.com/{id_}",
        "fields": {
            "headline": headline,
            "trailText": trail,
            "bodyText": body_text,
            "wordcount": wordcount,
        },
        "tags": tags or [],
    }


def make_page(items, pages=1):
    return {"response": {"status": "ok", "pages": pages, "results": items}}


@pytest.fixture(autouse=True)
def _reset_tagger_log():
    tagger.reset_unknown_section_log()


def test_ist_boundary_rolls_to_next_day():
    # 2026-12-24T19:00:00Z -> IST 2026-12-25 00:30 -> belongs to 2026-12-25
    item = make_item(id_="a", web_publication_date="2026-12-24T19:00:00Z")
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 25))
    assert len(articles) == 1
    assert articles[0].published_date_ist == date(2026, 12, 25)


def test_ist_boundary_stays_same_day():
    # 2026-12-24T18:29:00Z -> IST 2026-12-24 23:59 -> belongs to 2026-12-24
    item = make_item(id_="a", web_publication_date="2026-12-24T18:29:00Z")
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert len(articles) == 1
    assert articles[0].published_date_ist == date(2026, 12, 24)


def test_article_excluded_if_not_target_date():
    item = make_item(id_="a", web_publication_date="2026-12-24T18:29:00Z")
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 25))
    assert articles == []


def test_liveblog_type_is_dropped():
    item = make_item(id_="a", type_="liveblog")
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert articles == []


@pytest.mark.parametrize("bad_type", ["gallery", "audio", "video", "interactive"])
def test_non_article_types_are_dropped(bad_type):
    item = make_item(id_="a", type_=bad_type)
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert articles == []


def test_short_articles_are_dropped():
    item = make_item(id_="a", wordcount="150", body_text=" ".join(["word"] * 150))
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert articles == []


@pytest.mark.parametrize(
    "section",
    ["commentisfree", "crosswords", "thefilter", "thefilter-us", "puzzles", "membership", "australia-news"],
)
def test_excluded_sections_are_dropped(section):
    item = make_item(id_="a", section_id=section)
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert articles == []


def test_duplicate_id_across_pages_kept_once():
    item1 = make_item(id_="dup")
    item2 = make_item(id_="dup")
    page1 = make_page([item1])
    page2 = make_page([item2])
    articles = corpus.parse_results_for_day([page1, page2], date(2026, 12, 24))
    assert len(articles) == 1


def test_articles_sorted_by_id():
    item_b = make_item(id_="world/b")
    item_a = make_item(id_="world/a")
    page = make_page([item_b, item_a])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert [a.id for a in articles] == ["world/a", "world/b"]


def test_clean_text_strips_html_and_collapses_whitespace():
    assert corpus.clean_text("Hello   <b>world</b>\n\nagain") == "Hello world again"
    assert corpus.clean_text("A &amp; B") == "A & B"


def test_truncate_words():
    text = " ".join(str(i) for i in range(10))
    assert corpus.truncate_words(text, 3) == "0 1 2"
    assert corpus.truncate_words("short text", 10) == "short text"


def test_corpus_hash_is_deterministic_and_order_independent():
    item_a = make_item(id_="world/a")
    item_b = make_item(id_="world/b")

    articles_1 = corpus.parse_results_for_day([make_page([item_a, item_b])], date(2026, 12, 24))
    articles_2 = corpus.parse_results_for_day([make_page([item_b, item_a])], date(2026, 12, 24))

    hash_1 = corpus._corpus_hash(articles_1)
    hash_2 = corpus._corpus_hash(articles_2)
    assert hash_1 == hash_2
    assert len(hash_1) == 64


def test_topic_and_subtopic_assigned_via_tagger():
    item = make_item(id_="a", section_id="football")
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert articles[0].topic == "sports"
    assert articles[0].subtopic == "football"
    assert articles[0].tag_source == "section"


def test_empty_day_yields_empty_corpus():
    articles = corpus.parse_results_for_day([make_page([])], date(2026, 12, 24))
    assert articles == []
    day_corpus = DayCorpus(
        date=date(2026, 12, 24), articles=articles, corpus_sha256=corpus._corpus_hash(articles),
        fetched_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
    )
    assert day_corpus.articles == []


def test_zero_pages_of_results_yields_empty_corpus():
    articles = corpus.parse_results_for_day([], date(2026, 12, 24))
    assert articles == []


def test_very_long_body_is_kept_in_full_and_does_not_crash_parsing():
    huge_body = " ".join(f"word{i}" for i in range(50_000))
    item = make_item(id_="a", body_text=huge_body, wordcount=str(50_000))
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert len(articles) == 1
    assert articles[0].word_count == 50_000
    assert articles[0].body.split()[0] == "word0"
    assert articles[0].body.split()[-1] == "word49999"


def test_very_long_body_with_missing_wordcount_falls_back_to_counting_words():
    huge_body = " ".join(f"word{i}" for i in range(10_000))
    item = make_item(id_="a", body_text=huge_body, wordcount="")
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    assert articles[0].word_count == 10_000


def test_save_full_corpus_and_index(tmp_path):
    item = make_item(id_="world/a")
    page = make_page([item])
    articles = corpus.parse_results_for_day([page], date(2026, 12, 24))
    day_corpus = DayCorpus(
        date=date(2026, 12, 24),
        articles=articles,
        corpus_sha256=corpus._corpus_hash(articles),
        fetched_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
    )

    cache_dir = tmp_path / "cache"
    index_dir = tmp_path / "index"
    full_path = corpus.save_full_corpus(day_corpus, cache_dir=cache_dir)
    index_path = corpus.save_corpus_index(day_corpus, index_dir=index_dir)

    assert full_path.exists()
    assert index_path.exists()

    import json

    full_data = json.loads(full_path.read_text())
    assert full_data["articles"][0]["body"]

    index_data = json.loads(index_path.read_text())
    assert set(index_data["articles"][0].keys()) == {
        "id",
        "title",
        "url",
        "date",
        "topic",
        "subtopic",
        "word_count",
    }


@pytest.mark.parametrize(
    "item",
    [
        make_item(id_="film/2026/dec/23/clint-eastwood-obituary", section_id="film"),
        make_item(id_="books/2026/dec/24/a-life-in-letters", section_id="books", headline="Olivia Byard obituary"),
        make_item(id_="music/2026/dec/24/tribute", section_id="music", tags=[{"id": "tone/obituaries"}]),
    ],
)
def test_obituaries_are_dropped_whatever_their_section(item):
    assert corpus.parse_results_for_day([make_page([item])], date(2026, 12, 24)) == []


def test_ordinary_film_article_is_kept():
    item = make_item(id_="film/2026/dec/24/new-release-tops-box-office", section_id="film")
    assert len(corpus.parse_results_for_day([make_page([item])], date(2026, 12, 24))) == 1


def test_is_obituary_detection():
    assert corpus.is_obituary("https://www.theguardian.com/film/2026/dec/23/clint-eastwood-obituary")
    assert corpus.is_obituary("x/y", "Marta Mészáros obituary")
    assert corpus.is_obituary("x/y", "", ["tone/obituaries"])
    assert not corpus.is_obituary("sport/2026/dec/28/rashford-double-sinks-forest", "Rashford double sinks Forest")
