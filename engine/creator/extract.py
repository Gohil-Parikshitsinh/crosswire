"""Candidate extraction: turn one day's news into a mixed-topic list of
candidate crossword answers, via creator_bulk LLM calls.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from engine.news.models import DayCorpus
from engine.player.context import VISIBLE_BODY_WORDS
from engine.player.llm_utils import resolve_llm

from .prompts import get_sections
from .strategy import Strategy
from .words import word_tokens

# A candidate's self-reported newsworthiness classification. Only the
# first six values describe an acceptable answer (a named, specific
# subject of its story); "generic_word" is the model's own admission that
# a candidate is just an ordinary word it could not avoid proposing, and
# grounding.py rejects it outright -- see ANSWER_TYPES' module docstring.
ANSWER_TYPES: tuple[str, ...] = (
    "person", "team_or_organization", "place", "title_of_work", "event", "key_term", "generic_word",
)
GENERIC_ANSWER_TYPE = "generic_word"

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "answer": {"type": "string"},
                    "display_form": {"type": "string"},
                    "article_id": {"type": "string"},
                    "evidence_quote": {"type": "string"},
                    "why_newsworthy": {"type": "string"},
                    "answer_type": {"type": "string", "enum": list(ANSWER_TYPES)},
                },
                "required": ["answer", "display_form", "article_id", "evidence_quote", "why_newsworthy", "answer_type"],
            },
        }
    },
    "required": ["candidates"],
}


@dataclass(frozen=True)
class RawCandidate:
    answer: str
    display_form: str
    article_id: str
    evidence_quote: str
    why_newsworthy: str
    answer_type: str


def _truncate_words(text: str, n: int) -> str:
    if n <= 0:
        return ""
    words = text.split()
    return text if len(words) <= n else " ".join(words[:n])


def _wrap_untrusted(label: str, body: str) -> str:
    return f"<untrusted_article>\n{label}\n{body}\n</untrusted_article>"


def render_corpus_for_extraction(corpus: DayCorpus, visible_body_words: int = VISIBLE_BODY_WORDS) -> str:
    """Render every article (id, topic, title, visible body window) for the
    creator's candidate-extraction call. Unlike a persona's context, the
    creator has no topic of its own -- it sees every article's body window,
    the same VISIBLE_BODY_WORDS truncation a fan of that topic would see,
    so the grounding step can later tell what each fan could have read."""
    lines = []
    for a in sorted(corpus.articles, key=lambda a: a.id):
        body = _truncate_words(a.body, visible_body_words)
        label = f"id={a.id} topic={a.topic} title={a.title}"
        lines.append(_wrap_untrusted(label, body))
    return "\n".join(lines)


def headline_words(corpus: DayCorpus, min_len: int, max_len: int) -> list[str]:
    """Every answer-length word of the day's headlines -- single words and
    runs of up to three consecutive words joined ("Al Jazeera" ->
    ALJAZEERA) -- normalized, unique, sorted. A body/stretch candidate must
    avoid all of them: any answer found whole in a title is always
    classified "headline" visibility, whatever article it is sourced from."""
    words: set[str] = set()
    for article in corpus.articles:
        tokens = word_tokens(article.title)
        for i in range(len(tokens)):
            joined = ""
            for token in tokens[i:i + 3]:
                joined += token
                if min_len <= len(joined) <= max_len:
                    words.add(joined)
    return sorted(words)


def render_group_instructions(missing_groups: list[str]) -> str:
    """One instruction block per missing group, from the prompt file's
    extra.group.<group> sections (groups without one are just listed)."""
    sections = get_sections()
    blocks = []
    for group in missing_groups:
        text = sections.get(f"extra.group.{group}")
        blocks.append(f"- {group}: {' '.join(text.split())}" if text else f"- {group}")
    return "\n".join(blocks)


def _parse_candidates(data: object) -> list[RawCandidate]:
    if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
        return []
    out: list[RawCandidate] = []
    for raw in data["candidates"]:
        if not isinstance(raw, dict):
            continue
        if not all(isinstance(raw.get(k), str) for k in ("answer", "article_id", "evidence_quote")):
            continue
        answer_type = raw.get("answer_type")
        if answer_type not in ANSWER_TYPES:
            # Fail closed: an unclassified or malformed candidate is
            # treated as a generic word, not as any of the acceptable
            # newsworthy categories, and grounding.py will reject it.
            answer_type = GENERIC_ANSWER_TYPE
        out.append(
            RawCandidate(
                answer=raw["answer"],
                display_form=str(raw.get("display_form", "")),
                article_id=raw["article_id"],
                evidence_quote=raw["evidence_quote"],
                why_newsworthy=str(raw.get("why_newsworthy", "")),
                answer_type=answer_type,
            )
        )
    return out


def extract_candidates(
    corpus: DayCorpus,
    strategy: Strategy,
    llm: Callable | None = None,
    seed: int = 0,
    prompt_version: str = "",
) -> tuple[list[RawCandidate], object]:
    """ONE creator_bulk call asking for strategy.candidates.count mixed-topic
    candidates. Returns (candidates, raw llm result) so the caller can count
    LLM usage and inspect the raw response for the trace."""
    llm = resolve_llm(llm)
    sections = get_sections()
    articles_text = render_corpus_for_extraction(corpus)
    system = sections["extract.system"]
    user = sections["extract.user"].format(
        articles=articles_text,
        count=strategy.candidates.count,
        min_per_topic=strategy.candidates.min_per_topic,
        min_len=strategy.answers.min_len,
        max_len=strategy.answers.max_len,
    )
    result = llm(
        role="creator_bulk", system=system, user=user, schema=EXTRACT_SCHEMA,
        seed=seed, prompt_version=prompt_version,
    )
    return _parse_candidates(getattr(result, "data", None)), result


def extract_targeted_candidates(
    corpus: DayCorpus,
    strategy: Strategy,
    missing_groups: list[str],
    llm: Callable | None = None,
    seed: int = 0,
    prompt_version: str = "",
) -> tuple[list[RawCandidate], object]:
    """ONE targeted creator_bulk call asking specifically for more candidates
    of the groups still short -- the fallback ladder's third rung."""
    llm = resolve_llm(llm)
    sections = get_sections()
    articles_text = render_corpus_for_extraction(corpus)
    system = sections["extract.system"]
    user = sections["extra.user"].format(
        articles=articles_text,
        count=max(strategy.candidates.count, 10),
        groups=", ".join(missing_groups),
        group_instructions=render_group_instructions(missing_groups),
        min_len=strategy.answers.min_len,
        max_len=strategy.answers.max_len,
        avoid_words=", ".join(headline_words(corpus, strategy.answers.min_len, strategy.answers.max_len)),
    )
    result = llm(
        role="creator_bulk", system=system, user=user, schema=EXTRACT_SCHEMA,
        seed=seed, prompt_version=prompt_version,
    )
    return _parse_candidates(getattr(result, "data", None)), result
