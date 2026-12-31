# crosswire

News-driven crossword creator and player agents: Guardian articles are fetched
and tagged into a daily corpus, an LLM-driven creator builds crossword puzzles
from that corpus, and LLM-driven player agents solve them.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Copy `.env.example` to `.env` and fill in the keys your commands need (or
export them directly in your shell):

- `GUARDIAN_API_KEY` — Guardian Content API key, used by `run.py fetch`.
- `GEMINI_API_KEY` — Gemini API key, used by the LLM client/player.
- `GROQ_API_KEY` — Groq API key, used by the LLM client/player.

## Commands

All commands run from the repo root via `run.py`:

```bash
python run.py fetch --dates 2026-12-24..2026-12-28   # build a tagged news corpus (IST dates)
python run.py smoke                                   # live smoke test of configured LLM providers
```

`fetch` delegates to `engine.news.cli` and accepts its options, including
`--refresh` (bypass the cache) and `--allow-heldout` (required to fetch one of
the held-out evaluation dates).

Not yet implemented (built in the loop phase):

```bash
python run.py train    # TODO
python run.py final    # TODO
python run.py replay   # TODO
python run.py eval     # TODO
```

## Folder map

| Path | Contents |
| --- | --- |
| `engine/grid/` | Crossword grid engine: numbering, clue rules, solving, validation. |
| `engine/news/` | Guardian news fetching, tagging and daily corpus building. |
| `engine/llm/` | Shared LLM client: provider calls, caching, rate limiting, validation. |
| `engine/player/` | The player agent that solves a generated puzzle. |
| `engine/creator/` | The puzzle creator agent (built in parallel, see note below). |
| `engine/loop/` | Training/eval loop orchestration (TODO). |
| `web/` | Static web page for viewing/playing puzzles. |
| `prompts/` | Versioned LLM prompt templates. |
| `tools/` | Standalone checking scripts (e.g. `check_puzzle.py`). |
| `tests/` | Test suite, mirroring the `engine/` layout. |
| `outputs/` | Committed run artifacts: puzzles, logs, traces, corpus index. |
| `cache/llm/` | Committed cache of LLM responses (no prompt text). |
| `cache/news/` | Local-only Guardian fetch cache (git-ignored). |

## Results / write-up

TODO: summarize puzzle quality, player performance and any held-out evaluation
results once the training loop (`train`/`final`/`eval`) is built.
