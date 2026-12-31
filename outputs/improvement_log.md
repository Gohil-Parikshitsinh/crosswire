# Improvement log

One row per training round. E is the band-error sum (lower is better, 0 is the target); in band counts personas that solved 5 or 6 of 8 words.

| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-24 | 6 | 5 | 4 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 2, 'headline': 4, 'stretch': 0} | llm | composition.move->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} |

## Per-round notes

### Round 1 (2026-12-24)
- strategy: v0 -> v1
- reflection diagnosis: Round 1 had E=1 because current_affairs_fan solved 4 words (missing headline word 6D), while the requested stretch=1 slot could not be filled and fell back to a second body_sports word (4A/7A) that only helped sports_fan.
  - knob `composition.move` -> `{'from': 'stretch', 'to': 'headline'}`: applied -- Round 1 could not fill stretch=1 and fell back to extra body_sports, whereas moving that slot to headline gives all three personas another broadly solvable word.
- lessons added: ['Round 1 (4A, 7A): Requesting stretch=1 relaxed into an extra body_sports word, disproportionately benefiting sports_fan.', 'Round 1 (6D): Personas can still miss an own-topic headline word, so 5 headlines provide needed buffer to stay in the 5-6 band.']
