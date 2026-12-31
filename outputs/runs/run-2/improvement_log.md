# Improvement log

One row per training round. E is the band-error sum (lower is better, 0 is the target); in band counts personas that solved 5 or 6 of 8 words.

| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-24 | 6 | 5 | 4 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 2, 'headline': 4, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 0, 'headline': 5, 'stretch': 1}; clues.wordplay_max(llm)->0 |
| 2 | 2026-12-25 | 0 | 0 | 3 | 12 | 0/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 0, 'headline': 5, 'stretch': 1} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 0, 'headline': 2, 'stretch': 4} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.directness(llm)->5 |
| 3 | 2026-12-26 | 2 | 5 | 2 | 6 | 1/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.wordplay_max(llm)->0 |
| 4 | 2026-12-27 | 4 | 6 | 6 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 0, 'body_sports': 1, 'headline': 6, 'stretch': 0} |
| 5 | 2026-12-28 | 2 | 3 | 3 | 7 | 0/3 | {'body_current_affairs': 1, 'body_entertainment': 0, 'body_sports': 1, 'headline': 6, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.directness(llm)->5 |

## Per-round notes

### Round 1 (2026-12-24)
- strategy: v0 -> v1
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 0, 'headline': 5, 'stretch': 1}, expected_solves {'current_affairs_fan': 4.833333333333333, 'entertainment_fan': 5.666666666666667, 'sports_fan': 5.333333333333334} (moved body_sports -> headline, expected E 0.17, was 0.58)
- reflection diagnosis: No persona gave up (all made 8 attempts). Cross-topic body misses behaved as expected: 1D (body_entertainment) was solved only by entertainment_fan, 2A (body_current_affairs) only by current_affairs_fan, and 4A and 7A (body_sports) only by sports_fan; realized composition also substituted a second body_sports (7A) for the unavailable stretch slot. The sole unexpected miss driving band_error_sum E=1 was 6D (headline/current_affairs), which sports_fan and entertainment_fan solved but current_affairs_fan missed, pointing to clue trickiness (such as wordplay or indirectness) rather than topic unfamiliarity.
  - knob `composition.move` (allocator) -> `{'from': 'body_sports', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.wordplay_max` (llm) -> `0`: applied -- 6D (headline/current_affairs) was unexpectedly missed only by current_affairs_fan despite being in its own topic and a headline word, suggesting a wordplay clue tripped it up.
- lessons added: ['Round 1 (1D, 2A, 4A, 7A): body_<topic> words are solved reliably by their own topic fan and missed by the other two personas.', "Round 1 (6D): even a headline word in a persona's own topic can be missed if clue style introduces trickiness, pushing a borderline persona below the 5-6 band."]
- next round outcome: {'band_error_sum': 12, 'improved': False, 'personas_in_band': 0, 'round': 2, 'signed_bias': -4.5}

### Round 2 (2026-12-25)
- strategy: v1 -> v2
- reverted base to v0 (this round's E=12 >= best prior E=1 + 2)
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 5.0, 'entertainment_fan': 4.738095238095238, 'sports_fan': 5.5} (moved stretch -> headline, expected E 0.26, was 1.39)
- reflection diagnosis: Round 2 collapsed (E=12, 0/3 in band) primarily because the realized puzzle fell back from 5 headline and 1 stretch words to 2 headline and 4 stretch words (4D, 5D, 7A, 8A). current_affairs_fan solved all reachable headline and own-topic words (1D, 6D, 3D) and missed only body_entertainment (2A) and the 4 stretch words. However, early misses on stretch words 4D and 8A plus out-of-topic body_current_affairs 3D caused sports_fan to give up after 3 misses without ever reaching 1D, 2A, 5D, 6D, or 7A. entertainment_fan missed 4D, 8A, 3D, and then missed headline/sports word 6D, hitting its 4-miss give-up limit before reaching 1D (headline/entertainment) or 2A (body_entertainment).
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.directness` (llm) -> `5`: applied -- entertainment_fan missed headline/sports word 6D at directness 4, completing its 4-miss give-up streak before reaching 1D and 2A.
- lessons added: ['Round 2 (4D, 8A, 3D, 6D): early consecutive misses from fallback stretch words trigger give-ups before personas reach later solvable words (1D, 2A).', "Round 2 (6D): out-of-topic headline words can still be missed at directness 4 and complete a persona's give-up streak."]
- next round outcome: {'band_error_sum': 6, 'improved': True, 'personas_in_band': 1, 'round': 3, 'signed_bias': -2.5}

### Round 3 (2026-12-26)
- strategy: v2 -> v3
- reverted base to v0 (this round's E=6 >= best prior E=1 + 2)
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.076923076923077, 'entertainment_fan': 4.9, 'sports_fan': 4.3151515151515145} (moved stretch -> headline, expected E 1.71, was 3.04)
- reflection diagnosis: Entertainment_fan solved 5/8, but sports_fan (2/8, gave up on 6A, 7A, 1A before reaching 3D) and current_affairs_fan (2/8) fell well short of the 5-6 target. Notably, 7A (headline/current_affairs), 1A (body_current_affairs), and 5D (body_sports) were missed by all three personas including their own topic fans, while out-of-topic headlines 2D and 6A were solved only by entertainment_fan. With directness already at 5 and context_hint enabled, remaining clue trickiness (such as wordplay) is causing avoidable misses on otherwise solvable headline and in-topic words.
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.wordplay_max` (llm) -> `0`: applied -- At directness 5, eliminating the 1 allowed wordplay clue avoids tricky phrasing that can cause all personas to miss solvable headline/in-topic words like 7A, 1A, and 5D.
- lessons added: ['Round 3 (1A, 5D, 7A): even at directness 5 with context_hint=True, in-topic body words and headline words can be missed by all personas.', 'Round 3 (6A, 7A, 1A): sports_fan can still trigger its 3-miss give-up streak on consecutive out-of-topic headlines and body words even with stretch=0.']
- next round outcome: {'band_error_sum': 1, 'improved': True, 'personas_in_band': 2, 'round': 4, 'signed_bias': -0.16666666666666696}

### Round 4 (2026-12-27)
- strategy: v3 -> v4
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 0, 'body_sports': 1, 'headline': 6, 'stretch': 0}, expected_solves {'current_affairs_fan': 5.0, 'entertainment_fan': 5.2745098039215685, 'sports_fan': 4.791666666666667} (moved body_entertainment -> headline, expected E 0.21, was 1.15)
- reflection diagnosis: Round 4 had E=1 with entertainment_fan and current_affairs_fan both at 6/8 and no give-ups, while sports_fan finished at 4/8. Every persona solved 1A, 3D, 6A, and 7A, and missed out-of-topic body words (2D, 4D) as expected. Two misses explain sports_fan falling one short: 3A (headline/entertainment) was solved only by entertainment_fan and missed by both sports_fan and current_affairs_fan, and 5A (body_sports/current_affairs) was solved by current_affairs_fan but missed by sports_fan because its underlying topic was current_affairs. Because two personas are already at the top of the 5-6 target band and the allocator already shifted one body_entertainment slot to headline for next round, no clue-style knob change is needed.
  - knob `composition.move` (allocator) -> `{'from': 'body_entertainment', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
- lessons added: ['Round 4 (5A): a body_sports word from a current_affairs topic can be missed by sports_fan and solved by current_affairs_fan.', 'Round 4 (3A): a headline word in entertainment can still be solved only by entertainment_fan and missed by the other two personas.']
- next round outcome: {'band_error_sum': 7, 'improved': False, 'personas_in_band': 0, 'round': 5, 'signed_bias': -2.8333333333333335}

### Round 5 (2026-12-28)
- strategy: v4 -> v5
- reverted base to v0 (this round's E=7 >= best prior E=1 + 2)
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.083333333333334, 'entertainment_fan': 4.781366459627328, 'sports_fan': 4.071428571428571} (moved stretch -> headline, expected E 2.06, was 3.37)
- reflection diagnosis: Everyone under-solved (2, 3, 3 vs target 5-6, E=7) because four of the eight words went completely unsolved by their target or all personas: headline current_affairs words 1D and 6D were missed even by current_affairs_fan, body_sports word 5D was missed by sports_fan, and headline sports word 6A was missed by entertainment_fan and current_affairs_fan. Missing 5D right after 1D and 4D triggered sports_fan's 3-miss give-up streak before it ever reached 6A or 6D, while entertainment_fan also hit its 4-miss streak across 1D, 4D, 5D, and 6A, and headline entertainment word 7A was solved only by entertainment_fan. With the next puzzle's expected solves still below target (4.07 to 4.78), clues are overall too difficult or indirect.
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.directness` (llm) -> `5`: applied -- Multiple in-topic words (1D and 6D for current_affairs_fan, 5D for sports_fan) and cross-topic headlines (6A, 7A) were missed at directness 4, causing early give-up streaks.
- lessons added: ['Round 5 (1D, 6D, 5D): at directness 4, in-topic headline words (1D, 6D) and body words (5D) can still be missed by their own topic fan.', 'Round 5 (5D, 6A): missing an in-topic body word (5D) after earlier misses caused sports_fan to hit its 3-miss give-up streak before reaching a sports headline (6A).']
