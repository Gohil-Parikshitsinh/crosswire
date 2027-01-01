# crosswire: one-page write-up

> `{{...}}` = filled in after the held-out eval and final puzzles. Every other
> figure comes from `outputs/runs/run-{1..4}/` and `outputs/rounds/` (run 5).

## Key choices

- **Code decides, LLMs propose.** LLMs suggest answers, write clues and
  diagnose misses. Code checks grounding (verbatim quote, whole-word answer,
  matching topic), fills the grid, enforces clue rules and bounds, assigns
  visibility classes and clamps every strategy change.
- **Visibility classes** (`headline`, `body_<topic>`, `stretch`) mirror what
  each persona can read, so the 8-word composition steers personas separately.
- **Learner = allocator + reflection.** Code picks the composition from
  Beta-smoothed solve rates; a reflection LLM may change one clue-style knob
  and keep lessons. A round with E ≥ best + 2 restarts the next strategy
  from v0.
- **Free models, cached.** Gemini Flash-Lite/Flash create and play; the judge
  is gpt-oss-120b on Groq (another family). `replay` reproduces a run byte
  for byte from the committed cache.

## What I rejected

DSPy/MIPRO/GEPA (need hundreds of evaluations; I have 5 noisy rounds),
free-form prompt rewriting (untraceable drift), paid APIs (₹0 budget) and
extra accounts to dodge quotas.

## What the creator learned (5 training runs, same 5 days)

| Run | Change | E per round | Mean E | Personas in band |
|---|---|---|---|---|
| 1 | Reflection LLM tunes every knob | 1, 1, 7, 5, 1 | 3.0 | 7/15 |
| 2 | + code allocator owns composition | 1, 12, 6, 1, 7 | 5.4 | 5/15 |
| 3 | + title-only headline clues, bounds | 2, 2, 4, 10, 1 | 3.8 | 5/15 |
| 4 | + creator correctness fixes | 1, 2, 1, –, – | 1.3 (3 rounds) | 5/9 |
| 5 | + targeted body call, soft floors, breakfast filter | **0, 4, 4, 0, 1** | **1.8** | **9/15** |

1. **Knobs can't fix one persona.** Run 1's changes were all clue style,
   which moves every persona together; the entertainment fan stayed below
   band in 4/5 rounds.
2. **The allocator over-concentrated.** Run 2 kept adding headline words,
   yet headline solve rate *fell* (72% → 62%).
3. **"Headline" was mis-defined.** Any word in any title counted, even when
   its clue came from another article's body: those were solved 33% of the
   time vs 73% for title-sourced ones. Title-only clues brought run 3 back
   to 73%.
4. **Creator correctness bugs** surfaced next: word fragments (`ALJAZEE`,
   `TYRANNOS`, `BRENT` from "Brentford"), fallback grids breaking the bounds
   (run 3 round 4: 2 stretch words, E = 10) and topic mismatches (`LNER`
   matched inside "vuLNERable"). Fixed in code; headline solve rate hit 94%.
5. **The sports pool was too thin.** With fragments gone, nearly every
   sports name was also in a headline; run 4 lost rounds 4–5 to
   `creator_failed`. Run 5 asks explicitly for body-only names (goalscorers,
   horses, venues...), lets an empty body group's floor drop to 0 (never
   needed), and blocks violent/disaster articles as sources in code. Every
   round produced a puzzle; fans solved 72% of the own-topic body words they
   reached and 85% of headline words.

## Did it improve?

Within training, run 5 is the best: mean E 1.8, two rounds with all three
personas in band, no collapse. But runs share the same 5 days and E swings
0–12 with the day's news, so the real test is the paired held-out eval: v0
vs the final strategy (v5) on 2026-12-31, 2027-01-01 and 2027-01-02.
{{EVAL_TABLE}} Verdict: {{EVAL_VERDICT}}

## Known limitations

- **Clues still slip past the rules.** `RASHFORD` ("helped sink Nottingham
  Forest") is exactly the vague clue the prompt forbids; `PUTIN` (Ukraine
  truce) and `SOLAIA` (a wine heist) passed the breakfast rules, because
  the code filter is a word list and the judge is an LLM.
- **Day-to-day noise** is as large as any strategy effect (5 rounds, 1
  puzzle per day).
- **Player triage is only weakly persona-specific.** The three personas
  often attempt words in the same order (identical in run 5 round 1), so
  order barely reflects each fan's interests.
- **Perfect, all-or-nothing recall** of exactly what a persona may read, and
  no pencil-ins; give-ups come only from 3/4/6 straight misses.
- **Same model family** for creator and player, so clues may be easier for
  the player than for a person.
