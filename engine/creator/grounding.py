"""Grounding: fail-closed, code-side validation of every candidate the LLM
proposed. Nothing about a candidate's correctness -- the article it comes
from, the quote that backs it, its visibility class -- is ever trusted
from the LLM; everything here is recomputed against the day's corpus.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from engine.news.models import Article, DayCorpus
from engine.player.context import VISIBLE_BODY_WORDS
from engine.player.normalize import normalize_answer, normalize_loose

from .extract import GENERIC_ANSWER_TYPE, RawCandidate
from .words import contains_whole_word, word_tokens  # noqa: F401  (re-exported)

# Small stoplist of common words that make poor crossword answers even when
# they are technically grounded in an article.
STOPLIST = {
    "THE", "AND", "THIS", "THAT", "WITH", "FROM", "HAVE", "HAS", "HAD",
    "WILL", "WOULD", "COULD", "SHOULD", "THEIR", "THERE", "THESE", "THOSE",
    "WHICH", "ABOUT", "AFTER", "BEFORE", "WHERE", "WHEN", "WHAT", "WHO",
    "INTO", "OVER", "UNDER", "ALSO", "MORE", "MOST", "SOME", "SUCH",
    "BEEN", "WERE", "ARE", "WAS", "FOR", "NOT", "BUT", "ALL", "ONE",
    "NEW", "NOW", "OUT", "GET", "CAN", "YOU", "HIS", "HER", "ITS",
}

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


# Breakfast test, in code: an article whose title, trail text or first
# UNPLEASANT_SCAN_WORDS body words mention violence or disaster can never be
# the SOURCE of an answer (it stays in every persona's context -- news is
# news -- and still counts for visibility; it just can't supply a word or
# a clue). Whole-word matches of these terms and their plain -s/-es plurals.
UNPLEASANT_TERMS: tuple[str, ...] = (
    "killed", "dead", "death", "died", "drone", "strike", "attack", "bomb", "shooting", "murder",
    "war", "missile", "injured", "crash", "terror", "victims", "hostage", "stabbing", "flood",
    "earthquake", "cyclone",
)
UNPLEASANT_SCAN_WORDS = 100
_UNPLEASANT_TOKENS: frozenset[str] = frozenset(
    form for term in UNPLEASANT_TERMS for form in (term.upper(), term.upper() + "S", term.upper() + "ES")
)


def unpleasant_terms_in(article: Article) -> list[str]:
    """The violence/disaster terms found in the article's title, trail text
    or first UNPLEASANT_SCAN_WORDS body words (empty means it may be a source)."""
    body_start = " ".join(article.body.split()[:UNPLEASANT_SCAN_WORDS])
    tokens = word_tokens(f"{article.title} {article.trail_text} {body_start}")
    return sorted({t for t in tokens if t in _UNPLEASANT_TOKENS})


def is_unpleasant_source(article: Article) -> bool:
    return bool(unpleasant_terms_in(article))


# Visibility classes are checked in this order: a headline match always
# wins, then body matches by topic (in this fixed order), then stretch.
_BODY_TOPIC_ORDER: tuple[str, ...] = ("sports", "entertainment", "current_affairs")


@dataclass(frozen=True)
class GroundedCandidate:
    answer: str  # normalized, A-Z only
    display_form: str
    article_id: str
    article_topic: str  # the real news topic, from the article: sports/entertainment/current_affairs/other
    group: str  # visibility class: headline/body_sports/body_entertainment/body_current_affairs/stretch
    evidence_quote: str
    why_newsworthy: str
    answer_type: str
    source_title: str
    source_url: str
    source_date: str


def _body_window(article: Article, visible_body_words: int) -> str:
    if visible_body_words <= 0:
        return ""
    words = article.body.split()
    return " ".join(words[:visible_body_words])


def classify_visibility(
    norm_answer: str,
    corpus: DayCorpus,
    visible_body_words: int = VISIBLE_BODY_WORDS,
) -> str | None:
    """Compute an answer's visibility class from the WHOLE day's corpus, in
    code: a headline match anywhere beats a body match anywhere, which beats
    a stretch (other-topic body) match, regardless of which article the
    candidate was sourced from. Matches are whole words only (see
    contains_whole_word). Returns None if the answer appears nowhere a fan
    could have read it."""
    if not norm_answer:
        return None

    articles = sorted(corpus.articles, key=lambda a: a.id)

    for article in articles:
        if contains_whole_word(norm_answer, article.title):
            return "headline"

    for topic in _BODY_TOPIC_ORDER:
        for article in articles:
            if article.topic != topic:
                continue
            if contains_whole_word(norm_answer, _body_window(article, visible_body_words)):
                return f"body_{topic}"

    for article in articles:
        if article.topic != "other":
            continue
        if contains_whole_word(norm_answer, _body_window(article, visible_body_words)):
            return "stretch"

    return None


def _first_source(proposed: Article, corpus: DayCorpus, news_date: str, qualifies) -> tuple[Article | None, bool]:
    """The proposed article if it qualifies and passes the breakfast test,
    else the first same-day article (by id) that does. Returns (article,
    blocked): blocked is True when some qualifying article existed but every
    one failed the breakfast test."""
    blocked = False
    for article in [proposed] + sorted(corpus.articles, key=lambda a: a.id):
        if article is not proposed and article.published_date_ist.isoformat() != news_date:
            continue
        if not qualifies(article):
            continue
        if is_unpleasant_source(article):
            blocked = True
            continue
        return article, False
    return None, blocked


def _title_source(norm_answer: str, proposed: Article, corpus: DayCorpus, news_date: str) -> tuple[Article | None, bool]:
    """The article a headline word must be sourced from: the proposed one
    if its own title contains the answer, else the first same-day article
    (by id) whose title does -- never one failing the breakfast test."""
    return _first_source(proposed, corpus, news_date, lambda a: contains_whole_word(norm_answer, a.title))


def _group_topic(group: str) -> str:
    """The article topic a body/stretch group must be sourced from."""
    return "other" if group == "stretch" else group.removeprefix("body_")


def _body_source(
    norm_answer: str,
    group: str,
    proposed: Article,
    corpus: DayCorpus,
    news_date: str,
    visible_body_words: int,
) -> tuple[Article | None, bool]:
    """The article a body_<topic> (or stretch) word must be sourced from: one
    whose topic is <topic> ("other" for stretch) and whose VISIBLE body
    contains the answer as a whole word -- the proposed article if it
    qualifies, else the first same-day article (by id) that does; never one
    failing the breakfast test."""
    topic = _group_topic(group)

    def qualifies(article: Article) -> bool:
        return article.topic == topic and contains_whole_word(
            norm_answer, _body_window(article, visible_body_words)
        )

    return _first_source(proposed, corpus, news_date, qualifies)


def _evidence_sentence(norm_answer: str, article: Article, visible_body_words: int) -> str:
    """The first sentence of the article's visible body that contains the
    answer as a whole word (the whole visible window if none splits out)."""
    window = _body_window(article, visible_body_words)
    for sentence in _SENTENCE_SPLIT_RE.split(window):
        if contains_whole_word(norm_answer, sentence):
            return sentence
    return window


def _check_candidate(
    raw: RawCandidate,
    articles_by_id: dict[str, Article],
    corpus: DayCorpus,
    news_date: str,
    min_len: int,
    max_len: int,
    visible_body_words: int,
) -> tuple[GroundedCandidate | None, str | None]:
    article = articles_by_id.get(raw.article_id)
    if article is None:
        return None, "unknown_article_id"

    quote_norm = normalize_loose(raw.evidence_quote)
    title_norm = normalize_loose(article.title)
    body_norm = normalize_loose(_body_window(article, visible_body_words))
    if not quote_norm or (quote_norm not in title_norm and quote_norm not in body_norm):
        return None, "quote_not_verbatim"

    norm_answer = normalize_answer(raw.answer)
    norm_quote = normalize_answer(raw.evidence_quote)
    if not norm_answer or norm_answer not in norm_quote:
        return None, "answer_not_in_quote"
    if not contains_whole_word(norm_answer, raw.evidence_quote):
        # A fragment of a longer word or name (ALJAZEE from "Al Jazeera",
        # TYRANNOS from "Tyrannosaurus") is not a real answer.
        return None, "answer_not_whole_word"

    # normalize_answer already keeps A-Z only, so any answer that survives
    # down to here is already letters-only by construction.
    if not (min_len <= len(norm_answer) <= max_len) or len(norm_answer) > 9:
        return None, "length_out_of_bounds"

    if article.published_date_ist.isoformat() != news_date:
        return None, "wrong_date"

    if norm_answer in STOPLIST:
        return None, "stoplist_word"

    if raw.answer_type == GENERIC_ANSWER_TYPE:
        return None, "generic_word"

    group = classify_visibility(norm_answer, corpus, visible_body_words)
    if group is None:
        return None, "visibility_unresolved"

    evidence_quote = raw.evidence_quote
    if group == "headline":
        # Personas see every title but no trail text, and only their own
        # topic's bodies -- so a headline word is solvable only from a
        # title. Its source must be an article whose TITLE contains the
        # answer, and its evidence (all its clue may use) is that title,
        # never a body sentence from some other article.
        title_article, blocked = _title_source(norm_answer, article, corpus, news_date)
        if title_article is None:
            return None, "unpleasant_source" if blocked else "headline_title_source_missing"
        article = title_article
        evidence_quote = article.title
    else:
        # A body_<topic> word must come from a <topic> article's visible
        # body (stretch: an "other" article's), so its clue is written from
        # text the right fan actually reads. If the proposed article isn't
        # one, re-source to the article that is, and take the evidence from
        # that article's own visible body.
        body_article, blocked = _body_source(norm_answer, group, article, corpus, news_date, visible_body_words)
        if body_article is None:
            return None, "unpleasant_source" if blocked else "topic_source_missing"
        if body_article.id != article.id:
            evidence_quote = _evidence_sentence(norm_answer, body_article, visible_body_words)
        article = body_article

    candidate = GroundedCandidate(
        answer=norm_answer,
        display_form=raw.display_form or norm_answer.title(),
        article_id=article.id,
        article_topic=article.topic,
        group=group,
        evidence_quote=evidence_quote,
        why_newsworthy=raw.why_newsworthy,
        answer_type=raw.answer_type,
        source_title=article.title,
        source_url=article.url,
        source_date=article.published_date_ist.isoformat(),
    )
    return candidate, None


def ground_candidates(
    raw_candidates: list[RawCandidate],
    corpus: DayCorpus,
    news_date: str,
    min_len: int,
    max_len: int,
    visible_body_words: int = VISIBLE_BODY_WORDS,
) -> tuple[list[GroundedCandidate], list[dict]]:
    """Validate every raw candidate, fail closed. Returns (accepted,
    rejections); every rejection records the candidate and its reason."""
    articles_by_id = {a.id: a for a in corpus.articles}
    accepted: list[GroundedCandidate] = []
    rejections: list[dict] = []
    seen_answers: set[str] = set()
    used_articles: set[str] = set()

    for raw in raw_candidates:
        candidate, reason = _check_candidate(
            raw, articles_by_id, corpus, news_date, min_len, max_len, visible_body_words
        )
        if candidate is None:
            rejections.append(
                {"answer": raw.answer, "article_id": raw.article_id, "evidence_quote": raw.evidence_quote, "reason": reason}
            )
            continue
        if candidate.answer in seen_answers:
            rejections.append(
                {"answer": raw.answer, "article_id": raw.article_id, "evidence_quote": raw.evidence_quote, "reason": "duplicate_answer"}
            )
            continue
        if candidate.article_id in used_articles:
            rejections.append(
                {"answer": raw.answer, "article_id": raw.article_id, "evidence_quote": raw.evidence_quote, "reason": "article_already_used"}
            )
            continue
        seen_answers.add(candidate.answer)
        used_articles.add(candidate.article_id)
        accepted.append(candidate)

    return accepted, rejections
