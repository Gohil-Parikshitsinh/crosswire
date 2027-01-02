# crosswire: submission package

Everything here is a copy of a file generated elsewhere in the repo (the
source is given for each), so it can be re-checked or re-generated.

| File | What it is | Source |
|---|---|---|
| `final-1.json` | Final puzzle 1: 9x9, 8 words, news of **2026-12-31**, strategy v5, with all three personas' play logs. Solved 5 / 5 / 5 of 8 (sports / entertainment / current affairs), every persona in band. | `outputs/final/final-1.json` |
| `final-2.json` | Final puzzle 2: news of **2027-01-01**, strategy v5, with play logs. Solved 6 / 5 / 6 of 8, every persona in band. | `outputs/final/final-2.json` |
| `final-3.json` | *Added on Sunday*: news of **2027-01-02** (the day before submission), once that IST day has ended. | `outputs/final/final-3.json` |
| `improvement_log.md` | Human-readable improvement log of the final official training run (run 5): one row per round with per-persona solves, E, composition and what changed. | `outputs/improvement_log.md` |
| `improvement_log.jsonl` | The same log, machine-readable: one full JSON entry per round (metrics, diagnosis, allocator decision, reflection changes, judge summary, LLM calls). | `outputs/improvement_log.jsonl` |
| `writeup.md` | One-page write-up: key choices, what the creator learned across 5 training runs, held-out results, limitations. | `docs/writeup.md` |
| `writeup.pdf` | The write-up as a one-page A4 PDF. | `python tools/writeup_pdf.py docs/writeup.md submission/writeup.pdf` (reportlab) |

Every puzzle JSON here passes the official checker:

```bash
python tools/check_puzzle.py submission/final-1.json
```

Earlier training runs (1-4), the held-out eval table (`outputs/eval/eval_table.md`)
and a backup final-1..3 package (`outputs/backup/`) are in the repo; see
`README.md`.
