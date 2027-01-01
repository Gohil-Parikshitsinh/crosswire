# Improvement log

One row per training round. E is the band-error sum (lower is better, 0 is the target); in band counts personas that solved 5 or 6 of 8 words.

| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-24 | 5 | 5 | 5 | 0 | 3/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} |
| 2 | 2026-12-25 | 3 | 5 | 3 | 4 | 1/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} -> {'body_current_affairs': 2, 'body_entertainment': 2, 'body_sports': 1, 'headline': 3, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.directness(llm)->5 |
| 3 | 2026-12-26 | 4 | 4 | 3 | 4 | 0/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 2, 'headline': 4, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.wordplay_max(llm)->0 |
| 4 | 2026-12-27 | 5 | 5 | 5 | 0 | 3/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} |
| 5 | 2026-12-28 | 6 | 5 | 4 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.directness(llm)->5 |

## Per-round notes

### Round 1 (2026-12-24)
- strategy: v0 -> v1
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1}, expected_solves {'current_affairs_fan': 5.0, 'entertainment_fan': 5.0, 'sports_fan': 5.0} (no further move)
- reflection diagnosis: Round 1 achieved band_error_sum=0 with all three personas solving 5 of 8 words and no early give-ups (never_reached_by is empty for all words). All 4 headline words (1A, 2D, 5A, 7A) and 1D (body_current_affairs) were solved by all three personas, while 4D (stretch) was missed by all as expected. Unexpectedly, 3A (body_sports) was missed even by sports_fan and 6D (body_entertainment) was missed even by entertainment_fan, likely due to overly difficult clues or obscure answers for those two body entries; however, because everyone hit the 5-6 solve target and the allocator keeps composition unchanged, no knob change is needed yet.
  - knob `composition.move` (allocator) -> `None`: applied -- model-based allocation from pooled per-group solve-rate history
- lessons added: ['Round 1 (3A, 6D): body_sports and body_entertainment clues/answers can still miss their own topic fans, so monitor whether this recurs before raising directness.', 'Round 1 (1D): body_current_affairs answers can be accessible enough for all personas to solve, helping keep everyone in the 5-6 band.']
- next round outcome: {'band_error_sum': 4, 'improved': False, 'personas_in_band': 1, 'round': 2, 'signed_bias': -1.8333333333333335}

### Round 2 (2026-12-25)
- strategy: v1 -> v2
- creator succeeded with seed 2 after: seed 1: could not assemble a valid 8-word grid within the composition bounds (target {'headline': 4, 'body_sports': 1, 'body_entertainment': 1, 'body_current_affairs': 1, 'stretch': 1}, pool by group {'headline': 2, 'body_sports': 3, 'body_entertainment': 3, 'body_current_affairs': 2, 'stretch': 2}, bounds {'headline': (3, 5), 'body_sports': (1, 8), 'body_entertainment': (1, 8), 'body_current_affairs': (1, 8), 'stretch': (0, 1)})
- reverted base to v0 (this round's E=4 >= best prior E=0 + 2)
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.938888888888889, 'entertainment_fan': 5.338888888888889, 'sports_fan': 4.988888888888889} (moved stretch -> headline, expected E 0.07, was 1.07)
- reflection diagnosis: Round 2 had band_error_sum=4 (sports_fan=3, entertainment_fan=5, current_affairs_fan=3) largely because 1D (headline/current_affairs) was missed by all three personas and 1A (body_current_affairs) was missed by current_affairs_fan despite all eight words being attempted (sports_fan gave up on its final streak of 6A, 5D, 2D after missing 1A and 1D earlier). With the allocator shifting next round to 5 headlines and predicting 4.99, 5.34, and 4.94 solves, clue clarity is slightly too low to keep sports_fan and current_affairs_fan reliably in the 5-6 band.
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.directness` (llm) -> `5`: applied -- 1D (headline) was missed by all three personas and 1A (body_current_affairs) was missed by current_affairs_fan, indicating clues need maximum directness.
- lessons added: ['Round 2 (1D): headline answers can still be missed by all three personas when the clue is not direct enough.', 'Round 2 (1A): body_current_affairs answers can miss current_affairs_fan while being solved by another fan, contributing to under-solving.']
- lessons removed: ['Round 1 (3A, 6D): body_sports and body_entertainment clues/answers can still miss their own topic fans, so monitor whether this recurs before raising directness.']
- next round outcome: {'band_error_sum': 4, 'improved': True, 'personas_in_band': 0, 'round': 3, 'signed_bias': -1.8333333333333335}

### Round 3 (2026-12-26)
- strategy: v2 -> v3
- reverted base to v0 (this round's E=4 >= best prior E=0 + 2)
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.67948717948718, 'entertainment_fan': 5.17948717948718, 'sports_fan': 4.846153846153846} (moved stretch -> headline, expected E 0.47, was 1.60)
- reflection diagnosis: All three personas under-solved (sports_fan 4, entertainment_fan 4, current_affairs_fan 3; E=4) with no early give-ups (all 8 words reached). The shortfall was driven by two factors: first, realized composition fell back from 5 headlines to 4 headlines and 2 body_sports, and the extra body_sports word (1D) plus body_current_affairs (1A) were missed by all three personas including their own topic fans; second, two headline words failed to be universally solved (6A missed by entertainment_fan and current_affairs_fan; 7A missed by sports_fan). With clues.directness already at 5, remaining clue obscurity from wordplay likely hurt solvability on 1A, 1D, 6A, and 7A.
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.wordplay_max` (llm) -> `0`: applied -- With directness maxed at 5, reducing wordplay_max from 1 to 0 removes tricky wordplay clues that likely caused topic fans to miss their own body words (1A, 1D) and out-of-topic personas to miss headlines (6A, 7A).
- lessons added: ['Round 3 (1A, 1D): body_current_affairs and body_sports words can still be missed by their own topic fans, pushing scores below 5.', 'Round 3 (6A, 7A): headline answers are not always solved universally and can miss out-of-topic personas when clues are not straightforward.']
- next round outcome: {'band_error_sum': 0, 'improved': True, 'personas_in_band': 3, 'round': 4, 'signed_bias': -0.5}

### Round 4 (2026-12-27)
- strategy: v3 -> v4
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.974789915966386, 'entertainment_fan': 5.403361344537815, 'sports_fan': 5.117647058823529} (no further move)
- reflection diagnosis: Round 4 achieved perfect target performance (E=0, all 3 personas solving 5 words). Misses on 1A, 3D, and 5D were solely by non-fans of those topics, while each topic fan correctly solved their own body word. Misses on 2D occurred across all personas because stretch answers buried in unrelated articles are not recognized. Universal solves on all headline words (4A, 6D, 7A, 8A) confirm current clue directness and zero wordplay are ideally tuned.
  - knob `composition.move` (allocator) -> `None`: applied -- model-based allocation from pooled per-group solve-rate history
- lessons added: ['Round 4 (4A, 6D, 7A, 8A): Headline answers achieve universal solve rates across all personas when wordplay is eliminated and directness is high.', 'Round 4 (1A, 3D, 5D): Topic fans consistently solve their respective body clues under wordplay=0 and directness=4 without giving up.']
- lessons removed: ['Round 3 (1A, 1D): body_current_affairs and body_sports words can still be missed by their own topic fans, pushing scores below 5.']
- next round outcome: {'band_error_sum': 1, 'improved': False, 'personas_in_band': 2, 'round': 5, 'signed_bias': -0.5}

### Round 5 (2026-12-28)
- strategy: v4 -> v5
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.738636363636363, 'entertainment_fan': 5.340909090909091, 'sports_fan': 5.318181818181818} (no further move)
- reflection diagnosis: No persona gave up or left words unreached; all three topic fans solved their own body clue (1D, 3D, 4D) and missed out-of-topic body clues as expected. The only miss below target was current_affairs_fan solving 4 words instead of 5-6 because they missed two headline clues (2A and 7A) that both sports_fan and entertainment_fan solved, while entertainment_fan also missed headline 5A. With expected solves for current_affairs_fan at 4.74 and wordplay already at 0, slightly increasing clue directness can lift headline solve consistency without changing composition.
  - knob `composition.move` (allocator) -> `None`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.directness` (llm) -> `5`: applied -- current_affairs_fan missed headline clues 2A and 7A (both solved by the other two personas) and entertainment_fan missed 5A, leaving current_affairs_fan at 4 solves despite wordplay_max=0.
- lessons added: ['Round 5 (2A, 5A, 7A): Headline answers are still not universally solved at wordplay_max=0 and directness=4, with individual personas missing up to two headlines.']
- lessons removed: ['Round 4 (4A, 6D, 7A, 8A): Headline answers achieve universal solve rates across all personas when wordplay is eliminated and directness is high.']
