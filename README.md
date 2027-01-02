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
| Grounding: is the quote really in the article, is the answer a whole word of it, does the source topic match, does the source pass the breakfast filter? | **Code** (`engine/creator/grounding.py`) | Fail-closed, so the model can't hallucinate or be prompt-injected into an answer |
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
stretch 0–1. The creator's fallbacks never break them, with one exception:
if a body group has no candidate even after a targeted extra call, its
floor drops to 0 for that puzzle (logged as `floor_relaxed`). If the
creator still can't build a grid, it retries with creator seeds 2 and 3;
after that the round is logged as `creator_failed` and training moves on. The reflection LLM (`prompts/loop/reflect_v1.md`) reads the
play logs and diagnoses each miss (bad clue, obscure answer, or never
reached because the persona gave up). It may change **at most one**
clue-style knob (directness, wordplay_max, fill_in_blank_max, ...). Code
clamps that change to one step within bounds. It also keeps up to 6
lessons, which go into the creator prompt.

**Revert rule.** If a round's E ≥ best-so-far E + 2, the next strategy is
built from v0 (the baseline) instead of from the strategy that just failed.
One bad round can't push the creator into a drift spiral.

**Grounding + judge.** A word is rejected unless its evidence quote is a
verbatim substring of the source article and the answer is a **whole word**
(or joined multi-word name) of that quote, never a fragment. A headline word
is re-sourced to the same-day article whose *title* contains it; a
`body_<topic>` word must come from a `<topic>` article (stretch from
`other`). Obituaries are dropped from the news, and an article whose title,
trail or first 100 body words mention violence or disaster can't be an
answer's source (it stays in the personas' news). The judge (`engine/creator/judge.py`) then checks every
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
python tools/check_puzzle.py outputs/rounds/round-5/puzzle.json
```

`tools/check_local.py` runs the same check plus a few extra local ones. All
23 committed training puzzles (runs 1–5) pass `check_puzzle.py`.

## Results

> **Status:** training is complete; run 5 is the final official run and its
> strategy (v5) is the one `final` and `eval` use. Held-out days 2026-12-31
> and 2027-01-01 are done (final-1, final-2, eval). **2027-01-02 is pending**:
> it runs once that IST day has ended.

**Training runs** (same 5 days each; logs in `outputs/runs/run-N/` and, for
run 5, `outputs/improvement_log.md`). S/E/C = words solved of 8 by the
sports / entertainment / current-affairs fan; E = band error sum.

| Round | Run 1 | Run 2 | Run 3 | Run 4 | **Run 5 (final)** |
|---|---|---|---|---|---|
| 1 (12-24) | 6/5/4, E 1 | 6/5/4, E 1 | 5/4/4, E 2 | 4/5/5, E 1 | **5/5/5, E 0** |
| 2 (12-25) | 5/4/5, E 1 | 0/0/3, E 12 | 5/4/4, E 2 | 4/5/4, E 2 | 3/5/3, E 4 |
| 3 (12-26) | 3/1/4, E 7 | 2/5/2, E 6 | 3/4/4, E 4 | 4/5/5, E 1 | 4/4/3, E 4 |
| 4 (12-27) | 2/3/5, E 5 | 4/6/6, E 1 | 0/0/5, E 10 | creator_failed | **5/5/5, E 0** |
| 5 (12-28) | 6/4/6, E 1 | 2/3/3, E 7 | 4/5/6, E 1 | creator_failed | 6/5/4, E 1 |
| **Mean E** | 3.0 | 5.4 | 3.8 | 1.3 (3 rounds) | **1.8** |
| Personas in band | 7/15 | 5/15 | 5/15 | 5/9 | **9/15** |
| Headline words solved | 72% | 62% | 73% | 94% | 85% |
| Own-topic body words solved (when reached) | 79% | 69% | 53% | 64% | 72% |

What each run taught:

1. **Run 1: LLM-only knobs can't fix one persona.** The reflection LLM only
   changed clue style, which moves every persona together; the
   entertainment fan stayed below band in 4 of 5 rounds.
2. **Run 2: the allocator over-concentrated.** Code took over the
   composition, but kept adding headline words while their solve rate fell
   from 72% to 62%.
3. **Run 3: "headline" was mis-defined.** A word in *any* title counted as
   headline even when its clue came from another article's body (solved 33%
   vs 73% for title-sourced words). Title-only headline clues and bounds
   fixed that, and exposed creator bugs.
4. **Run 4: creator correctness fixes.** Whole-word answers (no `ALJAZEE`,
   `TYRANNOS`, `BRENT`), hard composition bounds, topic-matched sources,
   obituaries and australia-news excluded. Headline words reached 94%, but
   with fragments gone nearly every sports name was also in a headline, and
   rounds 4–5 were `creator_failed` (no sports body word at all).
5. **Run 5: thin sports pool fixed.** The extra-candidate call now asks
   each missing body group for body-only names (goalscorers, horses,
   venues, characters...) and lists every headline word to avoid; an empty
   body group may drop its floor (never needed); and violent/disaster
   articles can't be answer sources. Every round produced a puzzle, with
   two rounds at E = 0.

The training curve is still noisy: E swings from 0 to 12 with the day's
news, and all runs reuse the same 5 days. See
[docs/writeup.md](docs/writeup.md).

**Held-out evaluation: v0 vs final strategy (v5), same days, paired**
(`outputs/eval/eval_table.md`; creator seed 1, player seed 1, closed-book
play included):

| Day | v0 E | v5 E | Diff | In band (v0 → v5) | Give-ups | Closed-book leaks |
|---|---|---|---|---|---|---|
| 2026-12-31 | 2 | 0 | −2 | 1/3 → 3/3 | 0 / 0 | 0 / 0 |
| 2027-01-01 | 3 | 0 | −3 | 1/3 → 3/3 | 0 / 0 | 0 / 0 |
| 2027-01-02 | *pending* | *pending* | | | | |
| **Mean (2 days)** | **2.5** | **0.0** | **−2.5** | v5 better on 2/2 days | | |

**Verdict so far (2 Jan pending):** v5 beat v0 on both held-out days so
far, with every persona in band on v5's puzzles. That is a strong result
but a small sample: two days and one creator seed, so it is evidence, not
proof, and no significance claim is made. A second seed (`eval --seeds 2`,
seed 1 comes free from the cache) needs a fresh quota window.

Two loop-side changes made this possible (creator and player code stayed
frozen):

- **Eval harness fix** (`engine/loop/eval.py`): each (strategy, day, seed)
  now gets the same creator-seed retries as `train`/`final` (seed s, then
  100+s, 200+s). A pair that still fails is recorded as `creator_failed`
  instead of crashing, and the table is saved after every pair. Without it,
  the eval would have crashed on 31 Dec, where creator seed 1 finds no grid
  within the bounds for either strategy.
- **Backup builder** (`engine/loop/backup.py`): builds a backup final-1..3
  package into `outputs/backup/` only (spare day 2026-12-30 plus 31 Dec and
  1 Jan, all with v5, all passing the checker) in case 2 Jan can't be built
  in time.

**Final puzzles** (`outputs/final/final-{1,2,3}.json`, each with all three
personas' play logs; words solved of 8 by sports / entertainment /
current-affairs fans):

- **final-1 (2026-12-31): 5 / 5 / 5, E 0.** SANDOZ, STOKE, GEMINI, GOOGLE,
  BERLIN, EINSTEIN, BAZBALL, HOGMANAY. Built on creator seed 2 (seed 1 found
  no in-bounds grid).
- **final-2 (2027-01-01): 6 / 5 / 6, E 0.** STORM, OXFORD, GUCCI, FULMAR,
  REFORM, CARBON, NOVAK, SAKU. Creator seed 1.
- **final-3 (2027-01-02): pending.**

## Repo map

| Path | Contents |
|---|---|
| `run.py` | CLI: `fetch`, `smoke`, `train`, `final`, `eval`, `replay` |
| `engine/news/` | Guardian fetch, topic tagging, daily corpus, held-out date guard |
| `engine/creator/` | Extract → ground → select → clue → polish → judge (`creator.py` is the entry point) |
| `engine/grid/` | 9×9 grid solver, numbering, clue rules, validator |
| `engine/player/` | Persona context, triage, ordering, guessing, give-up rule |
| `engine/loop/` | Train / final / eval / replay / backup, metrics, allocator, reflection, controller, log writer |
| `engine/llm/` | Provider clients, cache, rate limiter, schema validation |
| `prompts/` | Versioned prompt templates (creator, player, reflection) |
| `strategy/` | `strategy_v0.json` baseline, `strategy_vN.json` from the latest run, `runs/run-N/` older runs |
| `outputs/improvement_log.{md,jsonl}` | Improvement log written by code: one entry per round |
| `outputs/rounds/`, `outputs/runs/run-N/` | Per-round puzzle, metrics, diagnosis, creator + player traces |
| `outputs/corpus_index/` | Metadata-only article index (no bodies) |
| `cache/llm/` | Committed LLM response cache (responses only, no prompts) |
| `tools/` | `check_puzzle.py` (official checker), `check_local.py`, `writeup_pdf.py` (write-up → PDF) |
| `submission/` | Submission package: final puzzles, improvement log, write-up (.md + .pdf); see `submission/SUBMISSION.md` |
| `web/` | Static web player: training rounds + final puzzles, AI play logs |
| `docs/writeup.md` | One-page write-up |
| `tests/` | pytest suite, same layout as `engine/` |

## Tests

```bash
pytest -q
```

362 tests, all passing, in about 15 s. Tests never
call a live API: every HTTP call, LLM call and sleep is mocked, and a
60-second timeout per test catches hangs. They cover grid solving and
numbering, clue rules, grounding (including prompt-injection cases), the
judge, the player's give-up rule and information isolation, the allocator's
maths and bounds, the controller's revert rule, creator seed retries and
`creator_failed` rounds, soft floors, the breakfast source filter, held-out
subsets for `final`/`eval`, cache robustness and key-leak checks.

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

- **Clues still slip past the rules.** Run 5's `RASHFORD` ("Player who
  helped sink Nottingham Forest...") is the vague kind of clue the prompt
  forbids, and the judge passed it. `PUTIN` (a Ukraine-truce story) and
  `SOLAIA` (a wine heist) got past the breakfast rules: the code filter is a
  word list, and the judge is an LLM.
- **Held-out puzzles have rough edges too.** final-1's `EINSTEIN` clue ("Title
  of the 1993 Philip Glass recording to clear your evening for") is
  awkward, and final-1 has both `GOOGLE` and `GEMINI` from the same article:
  grounding allows one word per article within one extraction call, but the
  extra-candidate pool is merged by answer only.
- **Eval vs final on 31 Dec use different v5 puzzles.** Creator seed 1
  fails there, so `final` built final-1 on retry seed 2 while the eval's
  seed-1 pair used retry seed 101. The 1 Jan eval puzzle *is* final-2.
- **Day-to-day noise.** 5 rounds per run, one puzzle per day, and E swings
  0–12 with the news, so the held-out paired eval, not the training curve,
  is the real test.
- **Player triage is only weakly persona-specific.** The three personas
  often attempt words in the same order (identical in run 5 round 1), so
  the order reflects each fan's interests only weakly.
- **Same model family** for creator and player (see above).
- **The player is not a person.** It reads only allowed articles but
  remembers them perfectly. Headline/body visibility is all-or-nothing. See
  the write-up.
- **Earlier runs keep their bugs.** Runs 1–3 contain creator bugs fixed
  later (fragments like `ALJAZEE`, out-of-bounds fallbacks, obituary
  sources); they are kept unchanged as the record of what was learned.
- **Free-tier quotas.** A provider outage or 429 can force a round onto the
  no-LLM fallback path (run 3 round 2, logged as `fallback`).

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
