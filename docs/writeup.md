# crosswire: one-page write-up (DRAFT)

> `{{...}}` = filled in after run 4 and the held-out eval. Every other figure
> comes from `outputs/runs/run-{1,2,3}/`.

## Key choices

- **Code decides, LLMs propose.** LLMs suggest answers, write clues and
  diagnose misses. Code checks grounding (the quote must be verbatim in the
  article), fills the grid, enforces clue rules, assigns visibility classes
  and clamps every strategy change.
- **Visibility classes.** Each answer is `headline` (in a title, which
  everyone sees), `body_<topic>` (only that fan reads it) or `stretch` (no
  one reads it). The 8-word composition across these groups steers each
  persona separately.
- **Learner = allocator + reflection.** Code picks the composition: the
  one-word move with the lowest expected band error, from Beta-smoothed
  solve rates. A reflection LLM may change one clue-style knob and keep
  lessons. After any round with E ≥ best + 2, the next strategy restarts
  from v0.
- **Free models.** The creator uses Gemini Flash-Lite and Flash, and the
  player uses Gemini 3.5 Flash-Lite (Gemma 4 was too slow at 16K
  tokens/minute). The judge is gpt-oss-120b on Groq, a different family.
  Responses are cached, so `replay` reproduces a run byte for byte.

## What I rejected

- **DSPy / MIPRO / GEPA / EvoPrompt.** They need hundreds of evaluations,
  and I have 5 noisy rounds.
- **Free-form prompt rewriting.** It drifts, and no change can be traced to
  a result.
- **Paid APIs** (budget ₹0) and **NewsAPI / NewsData** (no full text for
  past dates).
- **Extra accounts to get around quotas.** Quota failures take a logged
  no-LLM fallback path instead.

## What the creator learned

**Run 1, reflection changes every knob.** Its changes were all clue style,
which moves every persona together. entertainment_fan stayed below band in
4 of 5 rounds.

**Run 2, allocator owns composition.** entertainment_fan reached the band in
3 of 5 rounds. But the allocator kept adding headline words (6 in round 4)
while their solve rate *fell*, from 73% in run 1 to 62%. The cause:
`headline` was mis-defined. Any word in any title counted, even when its
clue was written from another article's body. Such words were solved 33% of
the time (6/18) versus 73% (85/117) for title-sourced ones. Run 2 had five
of them, run 1 had one.

**Run 3, title-only headline clues plus allocator bounds.** The headline
solve rate went back to 73% (48/66). The remaining failures were creator
bugs:
- truncated answers (`ALJAZEE`);
- compositions breaking the bounds on fallback (round 4 placed 2 stretch
  words early, and two personas gave up: E = 10);
- topic mismatches (a `body_sports` word about current affairs).

These were fixed before run 4. {{RUN4_LEARNED}}

## Did it improve?

**Not yet shown.** Mean E per run was 3.0, 5.4, then 3.8, which is no
trend, and E within a run swings from 1 to 12 with the day's news. The data
does show that each fix solved its own target: entertainment_fan in band
went from 1/5 rounds to 3/5 (allocator), and headline solve rate from 62% to
73% (title-only clues). Each fix then revealed the next bottleneck.

The real test is the paired held-out eval: v0 and the final strategy on the
same three unseen days (2026-12-31, 2027-01-01 and 2027-01-02, the day before
submission; 2026-12-29/30 are unused spares). Run 4: {{RUN4_TABLE}}. Eval: {{EVAL_TABLE}}.
Verdict: {{EVAL_VERDICT}}.

## Where the player is unlike a real person

- **Perfect recall of exactly what it may read** (every headline, plus 250
  words of each own-topic article) and nothing else.
- **All-or-nothing visibility.** A word is either in context or not. There
  is no "rings a bell".
- **Fixed solving order.** Most crossing letters first, then its own 0–3
  "answerability" rating.
- **No pencil-ins.** Crossing letters come only from words it fully solved.
- **Gives up only after 3, 4 or 6 misses in a row**, never from boredom.
- **Leftover world knowledge** may give it answers without the article.
  `--closed-book` play measures this, but it was off during training.
- **Same model family as the creator**, so it may find the clues easier
  than a person would.
