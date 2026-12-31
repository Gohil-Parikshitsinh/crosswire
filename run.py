"""crosswire CLI entrypoint.

Run from the repo root:
    python run.py fetch --dates 2026-12-24..2026-12-28
    python run.py smoke
"""
from __future__ import annotations

import typer

from engine.llm import smoke as llm_smoke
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


@app.command(help="TODO: train the creator/player loop. Not yet implemented.")
def train() -> None:
    typer.echo("TODO: `train` is not implemented yet (loop phase).", err=True)
    raise typer.Exit(code=1)


@app.command(help="TODO: run the final held-out evaluation pass. Not yet implemented.")
def final() -> None:
    typer.echo("TODO: `final` is not implemented yet (loop phase).", err=True)
    raise typer.Exit(code=1)


@app.command(help="TODO: replay a saved puzzle/session. Not yet implemented.")
def replay() -> None:
    typer.echo("TODO: `replay` is not implemented yet (loop phase).", err=True)
    raise typer.Exit(code=1)


@app.command(help="TODO: evaluate puzzles/results. Not yet implemented.")
def eval() -> None:
    typer.echo("TODO: `eval` is not implemented yet (loop phase).", err=True)
    raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
