# Improvement log

One row per training round. E is the band-error sum (lower is better, 0 is the target); in band counts personas that solved 5 or 6 of 8 words.

| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-24 | 6 | 5 | 4 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 2, 'headline': 4, 'stretch': 0} | llm | composition.move->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} |
| 2 | 2026-12-25 | 5 | 4 | 5 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} | llm | clues.directness->5; clues.wordplay_max->0 |
| 3 | 2026-12-26 | 3 | 1 | 4 | 7 | 0/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} | llm | clues.fill_in_blank_max->3; candidates.min_per_topic->5 |

## Per-round notes

### Round 1 (2026-12-24)
- strategy: v0 -> v1
- reflection diagnosis: Round 1 had E=1 because current_affairs_fan solved 4 words (missing headline word 6D), while the requested stretch=1 slot could not be filled and fell back to a second body_sports word (4A/7A) that only helped sports_fan.
  - knob `composition.move` -> `{'from': 'stretch', 'to': 'headline'}`: applied -- Round 1 could not fill stretch=1 and fell back to extra body_sports, whereas moving that slot to headline gives all three personas another broadly solvable word.
- lessons added: ['Round 1 (4A, 7A): Requesting stretch=1 relaxed into an extra body_sports word, disproportionately benefiting sports_fan.', 'Round 1 (6D): Personas can still miss an own-topic headline word, so 5 headlines provide needed buffer to stay in the 5-6 band.']
- next round outcome: {'band_error_sum': 1, 'improved': True, 'personas_in_band': 2, 'round': 2, 'signed_bias': -0.833333333333333}

### Round 2 (2026-12-25)
- strategy: v1 -> v2
- reflection diagnosis: The 5-1-1-1-0 composition successfully placed sports_fan and current_affairs_fan in band at 5 solves each, but entertainment_fan fell to 4 due to missing both a universally missed headline (7A) and an 'other'-categorized body_entertainment clue (2D). Ensuring headline clues are fully direct and free of wordplay will secure the 5-headline floor.
  - knob `clues.directness` -> `5`: applied -- Increase clue directness from 4 to 5 to make clues as clear and unambiguous as possible.
  - knob `clues.wordplay_max` -> `0`: applied -- Remove wordplay clues so personas are not misled by figurative or punny phrasing.
- lessons added: ['Round 2 (7A): Universal miss on a headline clue indicates indirect or wordplay phrasing undermines the headline safety floor.', "Round 2 (2D): A body_entertainment clue classified under 'other' was missed by entertainment_fan, showing persona affinity requires exact topic alignment."]
- next round outcome: {'band_error_sum': 7, 'improved': False, 'personas_in_band': 0, 'round': 3, 'signed_bias': -2.8333333333333335}

### Round 3 (2026-12-26)
- strategy: v2 -> v3
- reverted base to v0 (this round's E=7 >= best prior E=1 + 2)
- reflection diagnosis: Headline solve rates dropped significantly (1D and 7A had zero solves), which caused entertainment_fan and sports_fan to hit their consecutive miss thresholds early and quit before reaching or solving affinity body clues. Furthermore, 4 of 5 headlines were clustered in current affairs, exacerbating early misses for the other personas.
  - knob `clues.fill_in_blank_max` -> `3`: applied -- Fill-in-the-blank clues provide clearer structural hints that raise headline answer recognition above the quit threshold.
  - knob `candidates.min_per_topic` -> `5`: applied -- Four of five headlines were current affairs; raising topic minimum ensures a more balanced candidate pool across all three domains.
- lessons added: ['Round 3 (4D): entertainment_fan quit before ever reaching its own-topic body clue due to an early 4-miss streak on clustered non-affinity headlines.', 'Round 3 (1D, 7A): Max directness and zero wordplay alone do not guarantee headline solves without stronger clue formats like fill-in-the-blank.']
- lessons removed: ['Round 2 (7A): Universal miss on a headline clue indicates indirect or wordplay phrasing undermines the headline safety floor.']
