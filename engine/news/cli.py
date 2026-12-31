from __future__ import annotations

from datetime import date, timedelta

import typer

from . import corpus, tagger
from .config import ist_day_has_ended, is_heldout
from .fetch_guardian import (
    GuardianAPIError,
    GuardianAuthError,
    GuardianClient,
    GuardianKeyMissingError,
)
from .models import DayCorpus

app = typer.Typer(add_completion=False)


@app.callback()
def _callback() -> None:
    """engine.news.cli: Guardian news corpus builder."""


WARN_MIN_ARTICLES = 4
WARN_TOPICS = ("sports", "entertainment", "current_affairs")


def parse_dates(spec: str) -> list[date]:
    """Parse '--dates' as either a 'YYYY-MM-DD..YYYY-MM-DD' range or a
    comma-separated list of dates. Returns a sorted, de-duplicated list."""
    spec = spec.strip()
    dates: list[date] = []
    if ".." in spec:
        start_str, end_str = spec.split("..", 1)
        start = date.fromisoformat(start_str.strip())
        end = date.fromisoformat(end_str.strip())
        if end < start:
            raise ValueError(f"range end {end} is before start {start}")
        d = start
        while d <= end:
            dates.append(d)
            d += timedelta(days=1)
    else:
        for part in spec.split(","):
            part = part.strip()
            if part:
                dates.append(date.fromisoformat(part))
    return sorted(set(dates))


def _report_day(day_corpus: DayCorpus, calls_used: int, remaining_quota: str | None) -> None:
    articles = day_corpus.articles
    total = len(articles)
    by_topic: dict[str, int] = {}
    by_subtopic: dict[str, dict[str, int]] = {}
    for a in articles:
        by_topic[a.topic] = by_topic.get(a.topic, 0) + 1
        by_subtopic.setdefault(a.topic, {})
        by_subtopic[a.topic][a.subtopic] = by_subtopic[a.topic].get(a.subtopic, 0) + 1

    typer.echo(f"total: {total}")
    for topic in sorted(by_topic):
        subtopic_str = ", ".join(f"{k}={v}" for k, v in sorted(by_subtopic[topic].items()))
        typer.echo(f"  {topic}: {by_topic[topic]} ({subtopic_str})")

    typer.echo(f"API calls used: {calls_used}")
    typer.echo(f"remaining quota: {remaining_quota if remaining_quota is not None else 'unknown'}")

    if total == 0:
        typer.echo(f"WARNING: no articles found for {day_corpus.date.isoformat()}", err=True)

    for topic in WARN_TOPICS:
        count = by_topic.get(topic, 0)
        if count < WARN_MIN_ARTICLES:
            typer.echo(
                f"WARNING: topic '{topic}' has only {count} article(s) on "
                f"{day_corpus.date.isoformat()} (< {WARN_MIN_ARTICLES})",
                err=True,
            )


@app.command()
def fetch(
    dates: str = typer.Option(
        ..., "--dates", help="Date range 'YYYY-MM-DD..YYYY-MM-DD' or a comma-separated list"
    ),
    refresh: bool = typer.Option(False, "--refresh", help="Bypass cache and re-fetch from the API"),
    allow_heldout: bool = typer.Option(
        False, "--allow-heldout", help="Allow fetching held-out evaluation dates"
    ),
) -> None:
    """Fetch, tag and save a clean news corpus for each requested date (IST)."""
    try:
        requested_dates = parse_dates(dates)
    except ValueError as exc:
        typer.echo(f"Invalid --dates value: {exc}", err=True)
        raise typer.Exit(code=1)

    if not requested_dates:
        typer.echo("No dates given.", err=True)
        raise typer.Exit(code=1)

    heldout_requested = [d for d in requested_dates if is_heldout(d)]
    if heldout_requested and not allow_heldout:
        typer.echo(
            "Refusing to fetch held-out dates without --allow-heldout: "
            f"{', '.join(d.isoformat() for d in heldout_requested)}",
            err=True,
        )
        raise typer.Exit(code=1)

    not_yet_ended = [d for d in requested_dates if not ist_day_has_ended(d)]
    if not_yet_ended:
        typer.echo(
            "Refusing to fetch dates whose IST day has not ended yet: "
            f"{', '.join(d.isoformat() for d in not_yet_ended)}",
            err=True,
        )
        raise typer.Exit(code=1)

    try:
        client = GuardianClient()
    except GuardianKeyMissingError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1)

    tagger.reset_unknown_section_log()

    had_failure = False
    with client:
        for d in requested_dates:
            typer.echo(f"\n=== {d.isoformat()} ===")
            calls_before = client.stats.api_calls
            try:
                day_corpus = corpus.build_day(d, client, refresh=refresh)
            except GuardianAuthError:
                typer.echo("invalid Guardian key", err=True)
                raise typer.Exit(code=1)
            except GuardianAPIError as exc:
                typer.echo(f"Failed to fetch {d.isoformat()}: {exc}", err=True)
                had_failure = True
                continue

            calls_used = client.stats.api_calls - calls_before
            _report_day(day_corpus, calls_used, client.remaining_quota())

    if had_failure:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
