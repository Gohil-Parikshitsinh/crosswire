# crosswire

A crossword creator that teaches itself from news. Each round it builds a
9×9, 8-word crossword from one day of Guardian articles. Three fixed AI
player personas (sports, entertainment, current affairs fans) then solve it,
and the creator changes its own strategy so that each persona lands in the
target band of **5–6 of 8 words solved**.

**Play the puzzles:** <https://gohil-parikshitsinh.github.io/crosswire/>
(live once GitHub Pages is enabled; see [Deploying the web player](#deploying-the-web-player))
· **One-page write-up:** [docs/writeup.md](docs/writeup.md)

---

## How it works

```mermaid
flowchart LR
    N[Guardian articles<br/>one day, tagged by topic] --> C[Creator<br/>extract, ground, select,<br/>fill grid, clue, judge]
    S[(strategy vN<br/>JSON knobs + lessons)] --> C
    C --> P[Puzzle JSON<br/>8 words, 9x9]
    P --> SF[sports_fan]
    P --> EF[entertainment_fan]
    P --> CF[current_affairs_fan]
    SF & EF & CF --> L[Play logs<br/>per-word attempts]
    L --> M[Metrics<br/>E = band error sum,<br/>solve rate per visibility group]
    M --> A[Allocator<br/>pure code: composition]
    M --> R[Reflection LLM<br/>at most 1 clue-style knob + lessons]
    A & R --> V{Revert rule<br/>+ bounds check<br/>in code}
    V --> S2[(strategy vN+1)]
    S2 -. next round .-> C
```

One **training round** = one news date: create → play ×3 → metrics → update
strategy → write a log entry and commit. `train` runs 5 rounds over
2026-12-24..28. `final` builds 3 puzzles on the held-out dates (2026-12-31,
2027-01-01, 2027-01-02: the last is the day before submission) with the latest
strategy. `eval` compares strategy v0 with the latest strategy on those same
held-out dates. 2026-12-29 and 2026-12-30 are spare days, used by neither.

**Metric.** For each persona, band error = how far its solve count is from
the 5–6 band (so 4 or 7 gives 1, 2 gives 3). **E** is the sum over the three
personas. Lower is better, and 0 means every persona landed in band.

## Key design decisions

**Code decides, LLMs propose.** Every LLM output gets checked in code
before it is used.

| Step | Done by | Why |
|---|---|---|
| Candidate answers + evidence quote | LLM (`creator_bulk`) | Needs reading comprehension |
| Grounding: is the quote really in the article, and is the answer in the quote? | **Code** (`engine/creator/grounding.py`) | Fail-closed, so the model can't hallucinate or be prompt-injected into an answer |
| Visibility class of each answer | **Code** | Must match exactly what each persona can see |
| Grid fill (9×9, exact composition) | **Code** (randomised restarts + beam, `engine/grid/solver.py`) | Search problem, so it is deterministic per seed |
| Clue drafting / polishing | LLM | Writing quality |
| Clue rules (no answer in clue, length, etc.) | **Code** (`engine/grid/clue_rules.py`) | Hard constraints |
| Fairness / support review | LLM judge from a *different model family* | Second, independent semantic check |
| Composition for next round | **Code** allocator (`engine/loop/allocate.py`) | Statistical, so changes can be attributed |
| One clue-style knob + lessons | Reflection LLM, then clamped in code (`engine/loop/controller.py`) | Diagnosis of individual misses |

**Visibility classes.** Every answer is put in exactly one group, from what
a persona can actually read:

- `headline`: the answer appears in an article **title**. Every persona sees
  every title, so the clue is written from the title only, and the judge
  checks `solvable_from_title`.
- `body_<topic>`: the answer appears in the first 250 words of a body that
  only that topic's fan reads (`body_sports`, `body_entertainment`,
  `body_current_affairs`).
- `stretch`: the answer is only in the body of an `other`-topic article,
  which no persona reads.

The strategy's `composition` (for example 5 headline + 1 of each body + 0
stretch) is the main lever for steering each persona separately.

**Allocator + reflection.** The allocator estimates each persona's solve
probability per group from all rounds so far (Beta(1,1)-smoothed, pooled). It
then tries every composition one word-move away and picks the one with the
lowest expected E. The bounds are: each body group ≥ 1, headline 3–5,
stretch 0–1. The reflection LLM (`prompts/loop/reflect_v1.md`) reads the
play logs and diagnoses each miss (bad clue, obscure answer, or never
reached because the persona gave up). It may change **at most one**
clue-style knob (directness, wordplay_max, fill_in_blank_max, ...). Code
clamps that change to one step within bounds. It also keeps up to 6
lessons, which go into the creator prompt.

**Revert rule.** If a round's E ≥ best-so-far E + 2, the next strategy is
built from v0 (the baseline) instead of from the strategy that just failed.
One bad round can't push the creator into a drift spiral.

**Grounding + judge.** A word is rejected unless its evidence quote is a
verbatim substring of the source article and the answer is a substring of
that quote. A headline word is re-sourced to the same-day article whose
*title* contains it. The judge (`engine/creator/judge.py`) then checks every
word for supported, unique_fit, leaks_answer, breakfast_ok, news_specific
and fairness. A failed word is redrafted once, then dropped and reselected.

**Determinism.** Every LLM response is cached under `cache/llm/`, keyed by a
hash of model, prompt and parameters. The cache files store responses only,
never prompt text, and they are committed. With `CROSSWIRE_LLM_MODE=replay`,
any cache miss is an error, so `python run.py replay` re-runs training and
checks that the puzzles and metrics are byte-identical to the committed
ones. The grid solver and persona order are seeded and fixed.

## Models, and why

The budget was ₹0, so everything runs on free tiers. Model IDs live in
one file, `engine/llm/config.py`.

| Role | Model | Why |
|---|---|---|
| Creator bulk (extract, draft clues) | `gemini-3.1-flash-lite` | 500 requests/day, fast, good enough for structured extraction |
| Creator polish + reflection | `gemini-3.8-flash` (fallback `gemini-4-hydrogen`) | Strongest free model for writing and diagnosis, but only 20 requests/day, so it is used once per puzzle / round |
| Player (3 personas) | `gemini-3.5-flash-lite` (fallback `gemma-4-31b-it`) | Long news context × 3 personas × many guesses. Gemma 4 was the first choice, but its 16K tokens/minute cap made a round far too slow |
| Judge | `openai/gpt-oss-120b` on Groq | A **different model family** from the creator, so it doesn't share the creator's blind spots |

**Same-family caveat.** The creator and the player are both Gemini models.
A Gemini player may find Gemini-written clues easier than a person, or a
different model, would. The judge is independent, but the player is not.
That is a known limitation of the free-tier budget.

## Setup

Requires Python ≥ 3.11.

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -e ".[dev]"
```

Copy `.env.example` to `.env`, or export the variables:

| Variable | Needed for |
|---|---|
| `GUARDIAN_API_KEY` (free developer key) | `fetch`, `train`, `final`, `eval`, `replay`: article bodies are never committed, so every command that reads news rebuilds the corpus from the Guardian API (cached locally in `cache/news/`) |
| `GEMINI_API_KEY` | live creator / player / reflection calls |
| `GROQ_API_KEY` | live judge calls |
| `CROSSWIRE_LLM_MODE=replay` | optional: serve every LLM call from `cache/llm/`, so a cache miss is an error and no LLM keys are needed |

## Commands

All commands run from the repo root.

```bash
python run.py fetch --dates 2026-12-24..2026-12-28
```

```bash
python run.py train --dates 2026-12-24..2026-12-28
```

```bash
python run.py final --dates 2026-12-31,2027-01-01 --allow-heldout
```

```bash
python run.py final --dates 2027-01-02 --allow-heldout
```

```bash
python run.py eval --dates 2026-12-31,2027-01-01 --seeds 3
```

```bash
python run.py eval --dates 2027-01-02 --seeds 3
```

```bash
python run.py replay --dates 2026-12-24..2026-12-28
```

- `fetch` builds the tagged daily corpus. It writes a metadata-only index to
  `outputs/corpus_index/` and caches bodies in the gitignored `cache/news/`.
  Held-out dates need `--allow-heldout`.
- `train` runs 5 rounds and writes `outputs/rounds/round-N/` (puzzle,
  metrics, diagnosis, creator + player traces), `strategy/strategy_vN.json`,
  and `outputs/improvement_log.{jsonl,md}`. It commits after each round.
  `--closed-book` also plays every puzzle with no news at all, to measure
  answer leakage from world knowledge (this doubles player calls).
- `final` builds `final-1..3` on the held-out dates with the latest strategy
  (final-1 = 2026-12-31, final-2 = 2027-01-01, final-3 = 2027-01-02). It
  accepts any subset of those dates, so days can be built as each one ends
  in IST. It also writes them to `web/puzzles/`, rebuilding
  `web/puzzles/index.json` to list every final puzzle built so far.
  `outputs/final/final_manifest.json` records each puzzle's strategy
  version, and a run refuses to mix strategies across the three.
- `eval` is a paired comparison of v0 and the latest strategy on the
  held-out days, with creator seeds 1..N (`--seeds`, default 1). `--dates`
  runs a subset (default: all three); each run's rows are merged with
  earlier runs into one combined table, `outputs/eval/eval_table.md` (and
  `eval_summary.json`). It refuses a day until that day has ended in IST.
- `replay` checks determinism: it re-runs training from the committed LLM
  cache into `outputs/replay/` and diffs against the committed outputs.
  It needs no Gemini/Groq key, only a Guardian key to rebuild the corpus.
- `smoke` makes one live call per configured model.

**Checking a puzzle** (official checker, standard library only):

```bash
python tools/check_puzzle.py outputs/runs/run-3/rounds/round-5/puzzle.json
```

`tools/check_local.py` runs the same check plus a few extra local ones. All
15 committed training puzzles (runs 1–3) pass `check_puzzle.py`.

## Results

> **Status:** training runs 1–3 are complete. Run 4 (the official run, after
> the creator correctness fixes), the final puzzles and the held-out eval are
> **not done yet**. Everything in `{{...}}` is a placeholder.

**Training runs so far** (from `outputs/runs/run-N/improvement_log.md`):

| Run | Learner | E per round (R1..R5) | Mean E | Rounds with ≥2 personas in band |
|---|---|---|---|---|
| 1 | Reflection LLM changes every knob | 1, 1, 7, 5, 1 | 3.0 | 3/5 |
| 2 | + allocator owns composition | 1, 12, 6, 1, 7 | 5.4 | 2/5 |
| 3 | + title-only headline clues, allocator bounds | 2, 2, 4, 10, 1 | 3.8 | 1/5 |
| 4 (official) | + creator correctness fixes | {{RUN4_E_PER_ROUND}} | {{RUN4_MEAN_E}} | {{RUN4_IN_BAND}} |

The training numbers do **not** show steady improvement. Within each run, E
swings a lot from day to day, because the news itself changes. See
[docs/writeup.md](docs/writeup.md) for what changed between runs and why.

{{RUN4_TABLE}}

**Held-out evaluation: v0 vs final strategy, same 3 days, paired**
(`outputs/eval/eval_summary.json`):

{{EVAL_TABLE}}

**Final puzzles** (`outputs/final/final-{1,2,3}.json`, each with all three
personas' play logs): {{FINAL_PUZZLES_SUMMARY}}

## Repo map

| Path | Contents |
|---|---|
| `run.py` | CLI: `fetch`, `smoke`, `train`, `final`, `eval`, `replay` |
| `engine/news/` | Guardian fetch, topic tagging, daily corpus, held-out date guard |
| `engine/creator/` | Extract → ground → select → clue → polish → judge (`creator.py` is the entry point) |
| `engine/grid/` | 9×9 grid solver, numbering, clue rules, validator |
| `engine/player/` | Persona context, triage, ordering, guessing, give-up rule |
| `engine/loop/` | Train / final / eval / replay, metrics, allocator, reflection, controller, log writer |
| `engine/llm/` | Provider clients, cache, rate limiter, schema validation |
| `prompts/` | Versioned prompt templates (creator, player, reflection) |
| `strategy/` | `strategy_v0.json` baseline, `strategy_vN.json` from the latest run, `runs/run-N/` older runs |
| `outputs/improvement_log.{md,jsonl}` | Improvement log written by code: one entry per round |
| `outputs/rounds/`, `outputs/runs/run-N/` | Per-round puzzle, metrics, diagnosis, creator + player traces |
| `outputs/corpus_index/` | Metadata-only article index (no bodies) |
| `cache/llm/` | Committed LLM response cache (responses only, no prompts) |
| `tools/` | `check_puzzle.py` (official checker), `check_local.py` |
| `web/` | Static web player: training rounds + final puzzles, AI play logs |
| `docs/writeup.md` | One-page write-up |
| `tests/` | pytest suite, same layout as `engine/` |

## Tests

```bash
pytest -q
```

294 tests, all passing at the run-3 snapshot, in about 40 s. Tests never
call a live API: every HTTP call, LLM call and sleep is mocked, and a
60-second timeout per test catches hangs. They cover grid solving and
numbering, clue rules, grounding (including prompt-injection cases), the
judge, the player's give-up rule and information isolation, the allocator's
maths and bounds, the controller's revert rule, cache robustness and
key-leak checks. The test count may change as run-4 fixes land:
{{TEST_COUNT_FINAL}}.

## Security

See [SECURITY.md](SECURITY.md). In short:

- Keys are read from the environment only. The Gemini key travels in a
  header, never in a URL, and the Guardian key is redacted from every error.
- Article text is wrapped as untrusted data. Grounding is re-verified in
  code, so an injected instruction can't produce an answer.
- The player never sees answers or source URLs.
- Puzzle ids and dates are validated before they touch the filesystem.
- There is no `eval`/`exec`/`pickle`/`shell=True`. The only subprocess is
  `git` (argument list, no shell) for `train`'s per-round commit.
- The web page renders data with `textContent`, and source links must be
  http(s).

## Limitations

- **Small, noisy signal.** There are 5 rounds per run and one puzzle per day.
  Day-to-day variation in the news is as big as any strategy effect, so the
  held-out paired eval, not the training curve, is the real test.
- **Same model family** for creator and player (see above).
- **The player is not a person.** It reads only allowed articles but
  remembers them perfectly. Headline/body visibility is all-or-nothing. See
  the write-up.
- **Training puzzles have known creator bugs**, fixed before run 4. Examples:
  the truncated answer `ALJAZEE` (run 3, round 3), and realized compositions
  falling outside the allocator's bounds when the fallback ladder kicked in.
- Free-tier quotas: a provider outage or 429 can force a round onto the
  no-LLM fallback path. Run 3 round 2 is an example, and it is logged as
  `fallback`.

## Licence and data

Guardian article bodies are **never committed**. They are cached only in
`cache/news/`, which is gitignored. The repo holds only a metadata index
(id, title, url, date, topic, word count), and puzzles keep each word's
source title and URL for attribution. Guardian content is © Guardian News &
Media and used under the Guardian Open Platform terms.

## Deploying the web player

`.github/workflows/pages.yml` publishes `web/` to GitHub Pages on every push
to `main` that touches `web/`. One-time setup: **Settings → Pages → Build
and deployment → Source: GitHub Actions**. To run it by hand: **Actions →
Deploy web player to GitHub Pages → Run workflow**.
