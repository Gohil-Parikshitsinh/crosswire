# Improvement log

One row per training round. E is the band-error sum (lower is better, 0 is the target); in band counts personas that solved 5 or 6 of 8 words.

| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-24 | 5 | 4 | 4 | 2 | 1/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 4, 'stretch': 1} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 2, 'headline': 4, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.directness(llm)->5 |
| 2 | 2026-12-25 | 5 | 4 | 4 | 2 | 1/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} | fallback | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} |
| 3 | 2026-12-26 | 3 | 4 | 4 | 4 | 0/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.wordplay_max(llm)->0 |
| 4 | 2026-12-27 | 0 | 0 | 5 | 10 | 1/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} -> {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 3, 'stretch': 2} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.directness(llm)->5 |
| 5 | 2026-12-28 | 4 | 5 | 6 | 1 | 2/3 | {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0} | llm | composition.move(allocator)->{'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}; clues.wordplay_max(llm)->0 |

## Per-round notes

### Round 1 (2026-12-24)
- strategy: v0 -> v1
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.583333333333333, 'entertainment_fan': 5.083333333333334, 'sports_fan': 5.333333333333334} (moved stretch -> headline, expected E 0.42, was 0.83)
- reflection diagnosis: No persona gave up early, but overall solve counts were slightly depressed (entertainment_fan and current_affairs_fan each solved 4). Critically, 1D (body_entertainment) was missed by its own topic fan, 4A (body_sports) was missed by sports_fan, and 6D (headline) was missed by current_affairs_fan, showing clue phrasing at directness=4 was slightly too ambiguous for topic fans to consistently convert body entries.
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.directness` (llm) -> `5`: applied -- 1D and 4A were missed by their respective subject-matter fans, indicating clues need maximum explicitness to avoid false negatives on niche body terms.
- lessons added: ['Round 1: 1D (body_entertainment) and 4A (body_sports) missed by their own domain fans, showing directness=4 allows clues to be too oblique for obscure body terms.', 'Round 1: 6D (headline) was missed by current_affairs_fan despite topic alignment, indicating headline clues also require unambiguous framing.']
- next round outcome: {'band_error_sum': 2, 'improved': True, 'personas_in_band': 1, 'round': 2, 'signed_bias': -1.166666666666667}

### Round 2 (2026-12-25)
- strategy: v1 -> v2
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.586363636363637, 'entertainment_fan': 4.790909090909091, 'sports_fan': 5.1909090909090905} (no further move)
- fallback reason: RateLimited: rate limited, retry_after=None
  - knob `composition.move` (allocator) -> `None`: applied -- model-based allocation from pooled per-group solve-rate history
- next round outcome: {'band_error_sum': 4, 'improved': False, 'personas_in_band': 0, 'round': 3, 'signed_bias': -1.8333333333333335}

### Round 3 (2026-12-26)
- strategy: v2 -> v3
- reverted base to v0 (this round's E=4 >= best prior E=2 + 2)
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.404166666666667, 'entertainment_fan': 4.516666666666667, 'sports_fan': 4.65} (moved stretch -> headline, expected E 1.43, was 2.12)
- reflection diagnosis: All three personas scored below the 5-6 target (sports 3, entertainment 4, current affairs 4). Headline words 2D and 7A were missed by all three personas despite headlines usually being universally solvable, and sports_fan missed its own domain word 5D (body_sports). This indicates that remaining wordplay allowance (wordplay_max=1) or overly tricky clue construction is depressing solve rates across all personas.
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.wordplay_max` (llm) -> `0`: applied -- Headline clues 2D and 7A failed across all three personas; reducing wordplay to 0 eliminates punny or oblique cluing that undermines headline accessibility.
- lessons added: ['Round 3: Headline words 2D and 7A missed by all personas, showing that wordplay allowance can cause universal misses even on high-visibility headline items.', 'Round 3: 5D (body_sports) was missed by sports_fan, confirming body words need purely literal definitions or fill-in-the-blank formats to avoid domain misses.']
- next round outcome: {'band_error_sum': 10, 'improved': False, 'personas_in_band': 1, 'round': 4, 'signed_bias': -3.833333333333333}

### Round 4 (2026-12-27)
- strategy: v3 -> v4
- reverted base to v0 (this round's E=10 >= best prior E=2 + 2)
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 4.803258145363408, 'entertainment_fan': 4.272268907563026, 'sports_fan': 4.578571428571428} (moved stretch -> headline, expected E 1.35, was 2.79)
- reflection diagnosis: Sports_fan and entertainment_fan both failed to solve a single word because early grid placements forced them into immediate miss streaks (6A, 4A, 7A). 4A and 7A were fallback stretch words which are nearly unsolvable, causing sports_fan to quit after 3 misses before reaching any headline words. Furthermore, entertainment_fan missed headline word 1D, showing that clues.directness at 4 still permitted enough ambiguity for a headline item to fail.
  - knob `composition.move` (allocator) -> `{'from': 'stretch', 'to': 'headline'}`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.directness` (llm) -> `5`: applied -- Headline word 1D was missed by entertainment_fan and body_sports word 6A was missed by sports_fan; directness 4 leaves too much room for ambiguity on accessible items.
- lessons added: ['Round 4: Fallback stretch words (4A, 7A) placed early in the clue order trigger immediate 3- and 4-miss give-up streaks, blocking sports_fan and entertainment_fan from reaching headline words.', 'Round 4: Headline clue 1D missed by entertainment_fan confirms that clues.directness 4 still allows ambiguity on high-visibility items and must be at 5.']
- next round outcome: {'band_error_sum': 1, 'improved': True, 'personas_in_band': 2, 'round': 5, 'signed_bias': -0.5}

### Round 5 (2026-12-28)
- strategy: v4 -> v5
- allocator: composition {'body_current_affairs': 1, 'body_entertainment': 1, 'body_sports': 1, 'headline': 5, 'stretch': 0}, expected_solves {'current_affairs_fan': 5.06547619047619, 'entertainment_fan': 4.428030303030304, 'sports_fan': 4.517857142857142} (no further move)
- reflection diagnosis: No persona gave up this round (all attempted all 8 clues), and 4 of 5 headline clues (1D, 2A, 3A, 7A) were solved by everyone while 4D and 6A were solved by their respective topic fans. The sole band error came from sports_fan solving 4/8 after missing two sports-tagged items: headline/sports 2D (also missed by entertainment_fan) and body_sports 5D (missed by all three personas), indicating clue phrasing or wordplay difficulty on those items rather than give-up streaks.
  - knob `composition.move` (allocator) -> `None`: applied -- model-based allocation from pooled per-group solve-rate history
  - knob `clues.wordplay_max` (llm) -> `0`: applied -- Sports_fan missed both 2D (headline/sports) and 5D (body_sports) and entertainment_fan missed 2D despite directness=5 and expected solves around 4.4-4.5 next round; removing the remaining wordplay slot prevents wordplay phrasing from causing misses on accessible headline and own-topic clues.
- lessons added: ['Round 5: Missing 2D (headline/sports) and 5D (body_sports) left sports_fan at 4/8 despite attempting all 8 clues, showing clue phrasing or wordplay can still break own-topic and headline items at directness=5.']
