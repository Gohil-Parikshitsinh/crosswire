# crosswire: one-page write-up

## Key choices

- **Code decides, LLMs propose.** LLMs suggest answers, write clues and
  diagnose misses. Code checks grounding (verbatim quote, whole-word answer,
  matching topic), fills the grid, enforces clue rules and bounds, and
  clamps every strategy change.
- **Visibility classes** (`headline`, `body_<topic>`, `stretch`) mirror what
  each persona reads, so the 8-word composition steers personas separately.
- **Learner = allocator + reflection.** Code picks the composition from
  smoothed solve rates; a reflection LLM may change one clue-style knob.
  A round with E ≥ best + 2 restarts from v0.
- **Free models, cached.** Gemini creates and plays; the judge is
  gpt-oss-120b (another family). `replay` reproduces runs byte for byte.
- **Rejected:** DSPy/GEPA (too few evaluations), free-form prompt rewriting
  (untraceable drift), paid APIs (₹0 budget).

## What the creator learned (5 runs, same 5 days)

| Run | Change | E per round | Mean E |
|---|---|---|---|
| 1 | Reflection LLM tunes every knob | 1, 1, 7, 5, 1 | 3.0 |
| 2 | + code allocator owns composition | 1, 12, 6, 1, 7 | 5.4 |
| 3 | + title-only headline clues, bounds | 2, 2, 4, 10, 1 | 3.8 |
| 4 | + creator correctness fixes | 1, 2, 1, –, – | 1.3 (3 rounds) |
| 5 | + targeted body call, breakfast filter | **0, 4, 4, 0, 1** | **1.8** |

1. **Knobs can't fix one persona:** clue style moves everyone together.
2. **The allocator over-concentrated** on headline words while their solve
   rate fell (72% → 62%).
3. **"Headline" was mis-defined:** words clued from another article's body
   were solved 33% vs 73%. Title-only clues fixed it.
4. **Creator bugs:** word fragments (`ALJAZEE`, `BRENT` from "Brentford"),
   out-of-bounds fallback grids, topic mismatches. Fixing them left the
   sports pool empty and run 4 lost two rounds.
5. **Run 5** asks for body-only names (goalscorers, horses...) and blocks
   violent/disaster sources in code: every round built, 9/15 personas in
   band.

## Held-out results (strategy v5; 2 Jan pending)

Final puzzles: **final-1** (31 Dec) 5/5/5 and **final-2** (1 Jan) 6/5/6 words
solved by sports/entertainment/current-affairs fans, every persona in band.

| Day | v0 E | v5 E | In band v0 → v5 |
|---|---|---|---|
| 2026-12-31 | 2 | 0 | 1/3 → 3/3 |
| 2027-01-01 | 3 | 0 | 1/3 → 3/3 |
| 2027-01-02 | pending | pending | |

**Verdict so far:** v5 beat v0 on both held-out days (mean E 0.0 vs 2.5),
a strong but small result: two days, one creator seed, no significance
claim. Two loop fixes made the eval possible: the eval harness now uses the
creator's seed retries (it would have crashed on 31 Dec), and a backup
builder packages spare-day puzzles in case 2 Jan fails.

## Known limitations

- **Clues slip past the rules.** `RASHFORD` ("helped sink Nottingham
  Forest") is the vague kind the prompt forbids; `PUTIN` and `SOLAIA` (a
  heist) passed the breakfast rules; `EINSTEIN`'s clue is awkward; final-1
  has `GOOGLE` and `GEMINI` from one article (the one-word-per-article
  check doesn't span the extra-candidate call).
- **Eval vs final mismatch on 31 Dec:** seed 1 failed, so `final` used
  creator seed 2 but the eval used retry seed 101, a different v5 puzzle.
- **Noise:** E swings 0–12 with the day's news; 5 rounds, one puzzle a day.
- **Player triage is weakly persona-specific:** personas often attempt
  words in the same order.
- **Perfect, all-or-nothing recall** of what a persona may read; give-ups
  only after 3/4/6 straight misses.
- **Same model family** for creator and player.
