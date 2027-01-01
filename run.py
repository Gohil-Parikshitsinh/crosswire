"""crosswire CLI entrypoint.

Run from the repo root:
    python run.py fetch --dates 2026-12-24..2026-12-28
    python run.py smoke
    python run.py train --dates 2026-12-24..2026-12-28
    python run.py final --dates 2026-12-31,2027-01-01 --allow-heldout   # any subset of the held-out days
    python run.py final --dates 2027-01-02 --allow-heldout              # ...the rest once its IST day has ended
    python run.py eval --dates 2026-12-31,2027-01-01 --seeds 3          # merges into one combined table
    python run.py eval --dates 2027-01-02 --seeds 3

Held-out dates: 2026-12-31, 2027-01-01, 2027-01-02 (final-1..3). Spare
(never used): 2026-12-29, 2026-12-30. Training: 2026-12-24..2026-12-28.
    python run.py replay --dates 2026-12-24..2026-12-28
"""
from __future__ import annotations

import typer

from engine.llm import smoke as llm_smoke
from engine.loop import eval as eval_mod
from engine.loop import final as final_mod
from engine.loop import replay as replay_mod
from engine.loop import train as train_mod
from engine.news import cli as news_cli

app = typer.Typer(add_completion=False, help="crosswire: news-driven crossword creator and player agents.")


@app.command(
    name="fetch",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
    help="Fetch, tag and save a Guardian news corpus. Delegates to engine.news.cli; "
    "pass the same options (--dates, --refresh, --allow-heldout).",
)
def fetch(ctx: typer.Context) -> None:
    code = news_cli.app(args=["fetch", *ctx.args], prog_name="run.py", standalone_mode=False)
    raise typer.Exit(code=code or 0)


@app.command(help="Run the live LLM smoke test across configured providers/models.")
def smoke() -> None:
    raise typer.Exit(code=llm_smoke.main())


@app.command(help="Run the 5-round self-improvement training loop, one round per date.")
def train(
    dates: str = typer.Option(
        ..., "--dates",
        help="Exactly 5 training dates, e.g. '2026-12-24..2026-12-28' (never a held-out date).",
    ),
    closed_book: bool = typer.Option(
        False, "--closed-book/--no-closed-book",
        help="Also play every puzzle closed-book to measure answer leakage (doubles player calls; off by default).",
    ),
) -> None:
    try:
        parsed = news_cli.parse_dates(dates)
    except ValueError as exc:
        typer.echo(f"Invalid --dates value: {exc}", err=True)
        raise typer.Exit(code=1)
    try:
        code = train_mod.train(parsed, closed_book=closed_book)
    except train_mod.TrainingError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1)
    raise typer.Exit(code=code)


@app.command(
    help="Build final puzzles from the latest trained strategy: final-1..3 = held-out dates "
    "2026-12-31, 2027-01-01, 2027-01-02. Accepts any subset of them (each day only once its IST day "
    "has ended); web/puzzles/index.json always lists every final puzzle built so far."
)
def final(
    dates: str = typer.Option(
        ..., "--dates",
        help="One or more held-out dates, e.g. '2026-12-31,2027-01-01' (then '2027-01-02' on its own later).",
    ),
    allow_heldout: bool = typer.Option(
        False, "--allow-heldout", help="Required to use a held-out date (that is this command's normal use)."
    ),
) -> None:
    try:
        parsed = news_cli.parse_dates(dates)
    except ValueError as exc:
        typer.echo(f"Invalid --dates value: {exc}", err=True)
        raise typer.Exit(code=1)
    try:
        written = final_mod.run_final(parsed, allow_heldout=allow_heldout)
    except (ValueError, RuntimeError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1)
    for path in written:
        typer.echo(f"wrote {path}")
    status = final_mod.final_status()
    typer.echo(f"final puzzles built: {', '.join(status['built']) or 'none'}")
    typer.echo(f"still missing: {', '.join(status['missing']) or 'none -- final-1..3 complete'}")
    raise typer.Exit(code=0)


@app.command(
    help="Compare strategy v0 vs the latest trained strategy on held-out days (2026-12-31, 2027-01-01, "
    "2027-01-02). Rows from separate runs are merged into one combined table (outputs/eval/eval_table.md)."
)
def eval(
    dates: str = typer.Option(
        None, "--dates",
        help="Held-out dates to run now (default: all three), e.g. '2026-12-31,2027-01-01'; merged with earlier runs.",
    ),
    allow_not_ended: bool = typer.Option(
        False, "--allow-not-ended", help="Skip the check that every requested day's IST calendar day has ended."
    ),
    seeds: int = typer.Option(
        1, "--seeds", min=1,
        help="Build every held-out puzzle with creator seeds 1..N (player seed fixed); report per seed + mean.",
    ),
) -> None:
    try:
        parsed = news_cli.parse_dates(dates) if dates else None
    except ValueError as exc:
        typer.echo(f"Invalid --dates value: {exc}", err=True)
        raise typer.Exit(code=1)
    try:
        summary = eval_mod.run_eval(allow_not_ended=allow_not_ended, seeds=seeds, dates=parsed)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1)
    typer.echo(eval_mod.render_table(summary))
    typer.echo("written to outputs/eval/eval_summary.json and outputs/eval/eval_table.md")
    raise typer.Exit(code=0)


@app.command(help="Re-run training under CROSSWIRE_LLM_MODE=replay and assert byte-identical outputs.")
def replay(
    dates: str = typer.Option(..., "--dates", help="The same dates the committed training run used."),
) -> None:
    try:
        parsed = news_cli.parse_dates(dates)
    except ValueError as exc:
        typer.echo(f"Invalid --dates value: {exc}", err=True)
        raise typer.Exit(code=1)
    raise typer.Exit(code=replay_mod.run_replay(parsed))


if __name__ == "__main__":
    app()
