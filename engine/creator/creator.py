"""The creator agent: turns one day's news into a valid, fair, fun 9x9
crossword. create_puzzle() is the single entry point; everything else in
this package is a step it calls in order.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from engine.grid.solver import SolveResult, placements_to_words
from engine.models import Puzzle, Source, Word
from engine.news.models import Article, DayCorpus
from engine.player.context import VISIBLE_BODY_WORDS
from engine.player.llm_utils import resolve_llm

from .clues import build_valid_clues, polish_clues, redraft_clues
from .errors import CreatorError
from .extract import extract_candidates, extract_targeted_candidates
from .grounding import GroundedCandidate, ground_candidates
from .judge import judge_puzzle, recheck_clue_locally
from .prompts import get_prompt_version
from .select import select_words
from .strategy import (
    COMPOSITION_BOUNDS,
    Strategy,
    bounds_with_relaxed_floors,
    composition_within_bounds,
    load_strategy,
)

MAX_CLUE_REBUILD_ATTEMPTS = 5

DEFAULT_TRACES_DIR = Path("outputs") / "creator_traces"


@dataclass
class CreatorTrace:
    puzzle_id: str
    strategy_version: str
    news_date: str
    candidates_extracted: int
    candidates_accepted: int
    rejections: list[dict]
    selection_rung: str
    target_composition: dict[str, int]
    realized_composition: dict[str, int]
    placed_words: list[dict]
    judge_results: dict[str, dict]
    excluded_after_judge: list[str] = field(default_factory=list)
    llm_calls: dict[str, int] = field(default_factory=dict)
    composition_bounds: dict[str, list[int]] = field(
        default_factory=lambda: {g: list(b) for g, b in COMPOSITION_BOUNDS.items()}
    )
    floor_relaxed: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "puzzle_id": self.puzzle_id,
            "strategy_version": self.strategy_version,
            "news_date": self.news_date,
            "candidates_extracted": self.candidates_extracted,
            "candidates_accepted": self.candidates_accepted,
            "rejections": self.rejections,
            "selection_rung": self.selection_rung,
            "target_composition": self.target_composition,
            "realized_composition": self.realized_composition,
            "composition_bounds": self.composition_bounds,
            "floor_relaxed": self.floor_relaxed,
            "placed_words": self.placed_words,
            "judge_results": self.judge_results,
            "excluded_after_judge": self.excluded_after_judge,
            "llm_calls": self.llm_calls,
        }


def _visible_body(article: Article, visible_body_words: int) -> str:
    if visible_body_words <= 0:
        return ""
    return " ".join(article.body.split()[:visible_body_words])


def _build_words_meta(solve_result: SolveResult, pool: list[GroundedCandidate], corpus: DayCorpus) -> list[dict]:
    by_answer = {c.answer: c for c in pool}
    articles_by_id = {a.id: a for a in corpus.articles}
    placed = placements_to_words(solve_result)

    words_meta = []
    for w in placed:
        cand = by_answer[w["answer"]]
        article = articles_by_id[cand.article_id]
        words_meta.append(
            {
                "id": w["id"],
                "direction": w["direction"],
                "row": w["row"],
                "col": w["col"],
                "answer": w["answer"],
                "topic": cand.article_topic,
                "group": cand.group,
                "source_title": cand.source_title,
                "source_url": cand.source_url,
                "source_date": cand.source_date,
                "evidence_quote": cand.evidence_quote,
                # A headline word must be clued (and judged) from its title
                # alone -- that is all a non-topic persona ever sees of it.
                "visible_body": "" if cand.group == "headline" else _visible_body(article, VISIBLE_BODY_WORDS),
            }
        )
    return words_meta


def _save_trace(trace: CreatorTrace, traces_dir: Path) -> Path:
    traces_dir.mkdir(parents=True, exist_ok=True)
    path = traces_dir / f"{trace.puzzle_id}.json"
    path.write_text(json.dumps(trace.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _draft_structurally_valid_clues(
    solve_result: SolveResult,
    words_meta: list[dict],
    final_pool: list[GroundedCandidate],
    rung: str,
    realized_composition: dict[str, int],
    strategy: Strategy,
    llm: Callable,
    seed: int,
    prompt_version: str,
    corpus: DayCorpus,
    more_candidates_fn: Callable,
    call_counts: dict,
    floor_relaxed_out: list[str],
) -> tuple[dict[str, str], SolveResult, list[dict], list[GroundedCandidate], str, dict[str, int]]:
    """build_valid_clues' own retry budget can still return a clue that
    violates a structural rule (e.g. leaks its own answer) if the model
    fails to fix it in one redraft -- that clue_map is used regardless,
    since build_valid_clues' caller used to ignore its violations report
    entirely. Such a clue must never reach the judge or the final puzzle,
    so any word still failing validation here is excluded and the grid
    (solve_result included, so the puzzle's grid and word list never fall
    out of sync) is rebuilt, up to MAX_CLUE_REBUILD_ATTEMPTS times before
    giving up."""
    for attempt in range(MAX_CLUE_REBUILD_ATTEMPTS):
        clue_map, draft_calls, violations = build_valid_clues(words_meta, strategy, llm, seed, prompt_version)
        call_counts["creator_bulk"] += len(draft_calls)
        failing_ids = [wid for wid, v in violations.items() if v]
        if not failing_ids:
            return clue_map, solve_result, words_meta, final_pool, rung, realized_composition
        if attempt == MAX_CLUE_REBUILD_ATTEMPTS - 1:
            raise CreatorError(f"could not draft a structurally valid clue for: {failing_ids}")

        failing_answers = {w["answer"] for w in words_meta if w["id"] in failing_ids}
        reduced_pool = [c for c in final_pool if c.answer not in failing_answers]
        solve_result, final_pool, rung, realized_composition, floor_relaxed = select_words(
            reduced_pool, strategy, seed, more_candidates_fn=more_candidates_fn
        )
        floor_relaxed_out[:] = floor_relaxed
        words_meta = _build_words_meta(solve_result, final_pool, corpus)
    raise AssertionError("unreachable")


def create_puzzle(
    corpus: DayCorpus,
    strategy: Strategy | None = None,
    llm: Callable | None = None,
    puzzle_id: str = "",
    seed: int = 0,
    traces_dir: Path | None = None,
) -> tuple[Puzzle, CreatorTrace]:
    """Build one day's puzzle end to end: extract candidates, ground them in
    code, select 8 words matching the strategy's composition, draft and
    polish clues, have an independent judge review the whole puzzle, and
    assemble the final Puzzle (with plays=[] -- the player agent fills
    those in separately)."""
    llm = resolve_llm(llm)
    strategy = strategy or load_strategy()
    prompt_version = get_prompt_version()
    news_date = corpus.date.isoformat()
    puzzle_id = puzzle_id or news_date
    call_counts = {"creator_bulk": 0, "creator_polish": 0, "judge": 0}

    raw_candidates, _ = extract_candidates(corpus, strategy, llm=llm, seed=seed, prompt_version=prompt_version)
    call_counts["creator_bulk"] += 1
    pool, rejections = ground_candidates(
        raw_candidates, corpus, news_date,
        min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
    )

    def _more_candidates(missing_groups: list[str]) -> list[GroundedCandidate]:
        extra_raw, _ = extract_targeted_candidates(
            corpus, strategy, missing_groups, llm=llm, seed=seed, prompt_version=prompt_version
        )
        call_counts["creator_bulk"] += 1
        extra_pool, extra_rejections = ground_candidates(
            extra_raw, corpus, news_date,
            min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
        )
        rejections.extend(extra_rejections)
        return extra_pool

    solve_result, final_pool, rung, realized_composition, floor_relaxed = select_words(
        pool, strategy, seed, more_candidates_fn=_more_candidates
    )
    # floor_relaxed always describes the LATEST selection (clue rebuilds and
    # post-judge reselection may select again).
    floor_relaxed = list(floor_relaxed)
    words_meta = _build_words_meta(solve_result, final_pool, corpus)

    clue_map, solve_result, words_meta, final_pool, rung, realized_composition = _draft_structurally_valid_clues(
        solve_result, words_meta, final_pool, rung, realized_composition, strategy, llm, seed, prompt_version,
        corpus, _more_candidates, call_counts, floor_relaxed,
    )

    clue_map, _polish_result = polish_clues(words_meta, clue_map, strategy, llm, seed, prompt_version)
    call_counts["creator_polish"] += 1

    verdicts, _judge_result = judge_puzzle(words_meta, clue_map, llm, seed, prompt_version)
    call_counts["judge"] += 1

    excluded_ids: list[str] = []
    for w in words_meta:
        if verdicts[w["id"]].passed:
            continue
        new_map, regen_calls = redraft_clues(words_meta, strategy, [w["id"]], llm, seed, prompt_version)
        call_counts["creator_bulk"] += len(regen_calls)
        candidate_clue = new_map.get(w["id"], "")
        if candidate_clue and recheck_clue_locally(w["answer"], candidate_clue, w["source_title"]):
            clue_map[w["id"]] = candidate_clue
        else:
            excluded_ids.append(w["id"])

    if excluded_ids:
        excluded_answers = {w["answer"] for w in words_meta if w["id"] in excluded_ids}
        reduced_pool = [c for c in final_pool if c.answer not in excluded_answers]
        solve_result, final_pool, rung, realized_composition, reselect_relaxed = select_words(
            reduced_pool, strategy, seed, more_candidates_fn=_more_candidates
        )
        floor_relaxed[:] = reselect_relaxed
        words_meta = _build_words_meta(solve_result, final_pool, corpus)
        # The judge may be called at most once per puzzle: the replacement
        # words get a fresh clue draft (its own retry budget, including
        # this helper's own rebuild-on-violation budget) but no second
        # judge pass and no second polish pass.
        clue_map, solve_result, words_meta, final_pool, rung, realized_composition = _draft_structurally_valid_clues(
            solve_result, words_meta, final_pool, rung, realized_composition, strategy, llm, seed, prompt_version,
            corpus, _more_candidates, call_counts, floor_relaxed,
        )

    # select_words never places a grid outside the bounds; this guards the
    # invariant at the one point every path (initial selection, clue
    # rebuilds, post-judge reselection) converges on.
    final_bounds = bounds_with_relaxed_floors(floor_relaxed)
    if not composition_within_bounds(realized_composition, final_bounds):
        raise CreatorError(
            f"realized composition {realized_composition} is outside the bounds {final_bounds}"
        )

    word_objs = [
        Word(
            id=w["id"], direction=w["direction"], row=w["row"], col=w["col"],
            answer=w["answer"], clue=clue_map.get(w["id"], ""), topic=w["topic"],
            source=Source(title=w["source_title"], url=w["source_url"], published_date=w["source_date"]),
        )
        for w in words_meta
    ]

    puzzle = Puzzle(puzzle_id=puzzle_id, news_date=news_date, grid=solve_result.grid, words=word_objs, plays=[])

    trace = CreatorTrace(
        puzzle_id=puzzle_id,
        strategy_version=strategy.version,
        news_date=news_date,
        candidates_extracted=len(raw_candidates),
        candidates_accepted=len(pool),
        rejections=rejections,
        selection_rung=rung,
        target_composition=strategy.composition.as_dict(),
        realized_composition=realized_composition,
        placed_words=[{"id": w["id"], "answer": w["answer"], "group": w["group"], "topic": w["topic"]} for w in words_meta],
        judge_results={wid: v.to_dict() for wid, v in verdicts.items()},
        excluded_after_judge=excluded_ids,
        llm_calls=call_counts,
        floor_relaxed=list(floor_relaxed),
    )
    _save_trace(trace, traces_dir if traces_dir is not None else DEFAULT_TRACES_DIR)
    return puzzle, trace
