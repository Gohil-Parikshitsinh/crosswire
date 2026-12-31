# Improvement log

One row per training round. E is the band-error sum (lower is better, 0 is the target); in band counts personas that solved 5 or 6 of 8 words.

| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-24 | 6 | 5 | 4 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 2, 'headline': 4, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 0, 'headline': 5, 'stretch': 1}; clues.wordplay_max(llm)->0 |

## Per-round notes

### Round 1 (2026-12-24)
- strategy: v0 -> v1
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 0, 'headline': 5, 'stretch': 1}, expected_solves {'current_affairs_fan': 4.833333333333333, 'entertainment_fan': 5.666666666666667, 'sports_fan': 5.333333333333334} (moved body_sports -> headline, expected E 0.17, was 0.58)
- reflection diagnosis: No persona gave up (all made 8 attempts). Cross-topic body misses behaved as expected: 1D (body_entertainment) was solved only by entertainment_fan, 2A (body_current_affairs) only by current_affairs_fan, and 4A and 7A (body_sports) only by sports_fan; realized composition also substituted a second body_sports (7A) for the unavailable stretch slot. The sole unexpected miss driving band_error_sum E=1 was 6D (headline/current_affairs), which sports_fan and entertainment_fan solved but current_affairs_fan missed, pointing to clue trickiness (such as wordplay or indirectness) rather than topic unfamiliarity.
  - knob `composition.move` (allocator) -> `{'from': 'body_sports', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.wordplay_max` (llm) -> `0`: applied -- 6D (headline/current_affairs) was unexpectedly missed only by current_affairs_fan despite being in its own topic and a headline word, suggesting a wordplay clue tripped it up.
- lessons added: ['Round 1 (1D, 2A, 4A, 7A): body_<topic> words are solved reliably by their own topic fan and missed by the other two personas.', "Round 1 (6D): even a headline word in a persona's own topic can be missed if clue style introduces trickiness, pushing a borderline persona below the 5-6 band."]
