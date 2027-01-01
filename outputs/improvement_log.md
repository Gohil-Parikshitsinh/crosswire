# Improvement log

One row per training round. E is the band-error sum (lower is better, 0 is the target); in band counts personas that solved 5 or 6 of 8 words.

| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-24 | 4 | 5 | 5 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} -> {'body_current_affairs': 2, 'body_entertainment': 1, 'body_sports': 1, 'headline': 3, 'stretch': 1} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.directness(llm)->5 |
| 2 | 2026-12-25 | 4 | 5 | 4 | 2 | 1/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} -> {'body_current_affairs': 2, 'body_entertainment': 1, 'body_sports': 1, 'headline': 3, 'stretch': 1} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.wordplay_max(llm)->0 |

## Per-round notes

### Round 1 (2026-12-24)
- strategy: v0 -> v1
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 5.416666666666667, 'entertainment_fan': 5.5, 'sports_fan': 5.166666666666667} (moved stretch -> headline, expected E 0.00, was 0.35)
- reflection diagnosis: In round 1, sports_fan fell short of the 5-6 solve target with 4 solves primarily because it missed 3D (body_sports), a word within its own domain that should have been solved. While headline words had a 100% solve rate across all personas and entertainment/current affairs fans solved their respective body words, 3D was missed by everyone, indicating the clue was insufficiently direct or recognizable.
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.directness` (llm) -> `5`: applied -- sports_fan missed its own topic word 3D (body_sports), suggesting the clue phrasing was too indirect for the domain fan to identify.
- lessons added: ['Round 1 (3D): Body-topic words can be missed even by their target persona if clues lack maximum directness.', 'Round 1 (1A): Stretch words had a 0% solve rate across all three personas, confirming they act as near-universal misses.']
- next round outcome: {'band_error_sum': 2, 'improved': False, 'personas_in_band': 1, 'round': 2, 'signed_bias': -1.166666666666667}

### Round 2 (2026-12-25)
- strategy: v1 -> v2
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 5.541666666666667, 'entertainment_fan': 5.875, 'sports_fan': 5.458333333333333} (no further move)
- reflection diagnosis: No persona gave up early (all attempted 8 words), and all three headline words (1A, 3A, 4A) were solved by 100% of personas. The round's shortfalls (sports_fan=4, current_affairs_fan=4) stemmed from two factors: first, today's news only supported 3 headlines instead of the requested 5, forcing fallback to an extra body_current_affairs word (2D) and a stretch word (1D, missed by all three personas); second, current_affairs_fan missed 2D despite solving 5D and having directness=5 and context_hint=True, indicating 2D was either obscured by wordplay or too niche even for its target fan.
  - knob `composition.move` (allocator) -> `None`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.wordplay_max` (llm) -> `0`: applied -- With directness already at 5, eliminating the single allowed wordplay clue prevents clue obscurity from causing a target-persona miss like current_affairs_fan missing 2D.
- lessons added: ['Round 2 (2D): Even with maximum directness and context hints, a body-topic word can be missed by its own target persona if wordplay or answer obscurity obscures it.', 'Round 2 (1D): When daily news cannot supply enough headline candidates, composition falls back to stretch words like 1D that all personas miss.']
