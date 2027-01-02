# Held-out eval: v0 vs v5

E = band-error sum over the three personas (lower is better, 0 = every persona in band). Diff = latest - v0 (negative means the trained strategy did better).

| day | creator seed | v0 E | v5 E | diff | v0 in band | v5 in band | v0 give-ups | v5 give-ups |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-31 | 1 | 2 | 0 | -2 | 1/3 | 3/3 | 0 | 0 |
| 2027-01-01 | 1 | 3 | 0 | -3 | 1/3 | 3/3 | 0 | 0 |

| creator seed | days | mean v0 E | mean latest E | mean diff | latest better / worse / tied |
| --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-31, 2027-01-01 | 2.50 | 0.00 | -2.50 | 2 / 0 / 0 |

Mean over seeds: v0 E 2.50, v5 E 0.00, diff -2.50. Over all 2 (day, seed) pairs: mean diff -2.50; v5 better 2, worse 0, tied 0.

Coverage: INCOMPLETE -- held-out days covered: 2026-12-31, 2027-01-01; missing (day, seed) pairs: 2027-01-02/s1.
