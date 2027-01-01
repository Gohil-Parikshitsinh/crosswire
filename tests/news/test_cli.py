from datetime import date, datetime, timezone

import pytest
from typer.testing import CliRunner

from engine.news import cli
from engine.news.fetch_guardian import GuardianAPIError, GuardianAuthError
from engine.news.models import Article, DayCorpus

runner = CliRunner()


def test_parse_dates_range():
    assert cli.parse_dates("2026-12-24..2026-12-26") == [
        date(2026, 12, 24),
        date(2026, 12, 25),
        date(2026, 12, 26),
    ]


def test_parse_dates_single_day_range():
    assert cli.parse_dates("2026-12-24..2026-12-24") == [date(2026, 12, 24)]


def test_parse_dates_comma_list_dedup_and_sort():
    assert cli.parse_dates("2026-12-26,2026-12-24,2026-12-24") == [
        date(2026, 12, 24),
        date(2026, 12, 26),
    ]


def test_parse_dates_invalid_range_raises():
    with pytest.raises(ValueError):
        cli.parse_dates("2026-12-26..2026-12-24")


def _make_article(id_, topic, subtopic, day):
    return Article(
        id=id_,
        title=f"Title {id_}",
        url=f"https://example.com/{id_}",
        published_at_utc=datetime(day.year, day.month, day.day, 10, tzinfo=timezone.utc),
        published_date_ist=day,
        section_id="world",
        topic=topic,
        subtopic=subtopic,
        tag_source="section",
        trail_text="trail",
        body="body " * 250,
        word_count=250,
    )


def _make_corpus(day, topic_counts):
    articles = []
    i = 0
    for topic, subtopic, n in topic_counts:
        for _ in range(n):
            articles.append(_make_article(f"id-{i}", topic, subtopic, day))
            i += 1
    return DayCorpus(
        date=day,
        articles=articles,
        corpus_sha256="x" * 64,
        fetched_at=datetime.now(timezone.utc),
    )


def test_fetch_refuses_heldout_dates_without_flag(monkeypatch):
    monkeypatch.setenv("GUARDIAN_API_KEY", "testkey")
    result = runner.invoke(cli.app, ["fetch", "--dates", "2026-12-31"])
    assert result.exit_code == 1
    assert "held-out" in result.output
    assert "--allow-heldout" in result.output
    assert "2026-12-31" in result.output


def test_fetch_allows_heldout_dates_with_flag(monkeypatch):
    monkeypatch.setenv("GUARDIAN_API_KEY", "testkey")

    good_corpus = _make_corpus(
        date(2026, 12, 31),
        [("sports", "cricket", 5), ("entertainment", "film", 5), ("current_affairs", "world", 5)],
    )

    def fake_build_day(target_date, client, refresh=False):
        return good_corpus

    monkeypatch.setattr(cli.corpus, "build_day", fake_build_day)

    result = runner.invoke(cli.app, ["fetch", "--dates", "2026-12-31", "--allow-heldout"])
    assert result.exit_code == 0


def test_fetch_refuses_dates_whose_ist_day_has_not_ended(monkeypatch):
    monkeypatch.setenv("GUARDIAN_API_KEY", "testkey")
    # A far-future date, so this never turns into a past day as the
    # calendar moves on (the guard itself is time-dependent).
    result = runner.invoke(cli.app, ["fetch", "--dates", "2099-01-01"])
    assert result.exit_code == 1
    assert "IST day has not ended yet" in result.output
    assert "2099-01-01" in result.output


def test_fetch_missing_api_key(monkeypatch):
    monkeypatch.delenv("GUARDIAN_API_KEY", raising=False)
    result = runner.invoke(cli.app, ["fetch", "--dates", "2026-12-24"])
    assert result.exit_code == 1
    assert "GUARDIAN_API_KEY" in result.output


def test_fetch_warns_on_thin_topics(monkeypatch):
    monkeypatch.setenv("GUARDIAN_API_KEY", "testkey")

    day_corpus = _make_corpus(
        date(2026, 12, 24),
        [("sports", "cricket", 2), ("entertainment", "film", 5), ("current_affairs", "world", 5)],
    )

    def fake_build_day(target_date, client, refresh=False):
        return day_corpus

    monkeypatch.setattr(cli.corpus, "build_day", fake_build_day)

    result = runner.invoke(cli.app, ["fetch", "--dates", "2026-12-24"])
    assert result.exit_code == 0
    assert "sports' has only 2" in result.output
    assert "entertainment" in result.output
    assert "total: 12" in result.output


def test_fetch_continues_after_day_failure(monkeypatch):
    monkeypatch.setenv("GUARDIAN_API_KEY", "testkey")

    good_corpus = _make_corpus(
        date(2026, 12, 25),
        [("sports", "cricket", 5), ("entertainment", "film", 5), ("current_affairs", "world", 5)],
    )

    def fake_build_day(target_date, client, refresh=False):
        if target_date == date(2026, 12, 24):
            raise GuardianAPIError("Guardian API error 500: boom")
        return good_corpus

    monkeypatch.setattr(cli.corpus, "build_day", fake_build_day)

    result = runner.invoke(cli.app, ["fetch", "--dates", "2026-12-24,2026-12-25"])
    assert result.exit_code == 1
    assert "Failed to fetch 2026-12-24" in result.output
    assert "total: 15" in result.output


def test_fetch_stops_immediately_on_auth_error(monkeypatch):
    monkeypatch.setenv("GUARDIAN_API_KEY", "testkey")

    calls = []

    def fake_build_day(target_date, client, refresh=False):
        calls.append(target_date)
        raise GuardianAuthError("invalid Guardian key")

    monkeypatch.setattr(cli.corpus, "build_day", fake_build_day)

    result = runner.invoke(cli.app, ["fetch", "--dates", "2026-12-24,2026-12-25"])
    assert result.exit_code == 1
    assert "invalid Guardian key" in result.output
    assert calls == [date(2026, 12, 24)]
