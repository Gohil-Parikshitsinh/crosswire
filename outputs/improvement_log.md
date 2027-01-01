# Improvement log

One row per training round. E is the band-error sum (lower is better, 0 is the target); in band counts personas that solved 5 or 6 of 8 words.

| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-24 | 5 | 5 | 5 | 0 | 3/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} |

## Per-round notes

### Round 1 (2026-12-24)
- strategy: v0 -> v1
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1}, expected_solves {'current_affairs_fan': 5.0, 'entertainment_fan': 5.0, 'sports_fan': 5.0} (no further move)
- reflection diagnosis: Round 1 achieved band_error_sum=0 with all three personas solving 5 of 8 words and no early give-ups (never_reached_by is empty for all words). All 4 headline words (1A, 2D, 5A, 7A) and 1D (body_current_affairs) were solved by all three personas, while 4D (stretch) was missed by all as expected. Unexpectedly, 3A (body_sports) was missed even by sports_fan and 6D (body_entertainment) was missed even by entertainment_fan, likely due to overly difficult clues or obscure answers for those two body entries; however, because everyone hit the 5-6 solve target and the allocator keeps composition unchanged, no knob change is needed yet.
  - knob `composition.move` (allocator) -> `None`: applied -- model-based allocation from pooled per-group solve-rate history
- lessons added: ['Round 1 (3A, 6D): body_sports and body_entertainment clues/answers can still miss their own topic fans, so monitor whether this recurs before raising directness.', 'Round 1 (1D): body_current_affairs answers can be accessible enough for all personas to solve, helping keep everyone in the 5-6 band.']
