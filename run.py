"""crosswire CLI entrypoint.

Run from the repo root:
    python run.py fetch --dates 2026-12-24..2026-12-28
    python run.py smoke
    python run.py train --dates 2026-12-24..2026-12-28
    python run.py final --dates 2026-12-30,2026-12-31,2027-01-01 --allow-heldout
    python run.py eval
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


@app.command(help="Build 3 held-out puzzles (final-1..3) from the latest trained strategy.")
def final(
    dates: str = typer.Option(..., "--dates", help="Exactly 3 dates, usually the held-out dates."),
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
    raise typer.Exit(code=0)


@app.command(help="Compare strategy v0 vs the latest trained strategy on the 3 held-out days.")
def eval(
    allow_not_ended: bool = typer.Option(
        False, "--allow-not-ended", help="Skip the check that every held-out day's IST calendar day has ended."
    ),
    seeds: int = typer.Option(
        1, "--seeds", min=1,
        help="Build every held-out puzzle with creator seeds 1..N (player seed fixed); report per seed + mean.",
    ),
) -> None:
    try:
        summary = eval_mod.run_eval(allow_not_ended=allow_not_ended, seeds=seeds)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1)
    typer.echo(f"latest strategy: {summary['latest_strategy_version']}")
    for seed_summary in summary["per_seed"]:
        typer.echo(
            f"seed {seed_summary['seed']}: mean E v0 {seed_summary['mean_E_v0']:.2f}, "
            f"latest {seed_summary['mean_E_latest']:.2f}, diff {seed_summary['mean_E_diff']:+.2f}, "
            f"sign count {seed_summary['sign_count']}"
        )
    mean = summary["mean_over_seeds"]
    typer.echo(
        f"mean over {summary['seeds']} seed(s): E v0 {mean['mean_E_v0']:.2f}, "
        f"latest {mean['mean_E_latest']:.2f}, diff (latest - v0) {mean['mean_E_diff']:+.2f}"
    )
    typer.echo(f"sign count over all (seed, day) pairs: {summary['sign_count']}")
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
