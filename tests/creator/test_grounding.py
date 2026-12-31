from __future__ import annotations

from engine.creator.extract import RawCandidate
from engine.creator.grounding import classify_visibility, ground_candidates
from engine.player.normalize import normalize_answer

from conftest import NEWS_DATE, WORDS


def _raw(meta_key: str, **overrides) -> RawCandidate:
    """Build a RawCandidate grounded in WORDS[meta_key]'s own article/quote
    by default; pass e.g. answer=... or evidence_quote=... to override."""
    meta = WORDS[meta_key]
    base = dict(
        answer=meta_key, display_form=meta_key.title(), article_id=meta["article"],
        evidence_quote=meta["quote"], why_newsworthy="newsworthy", answer_type="key_term",
    )
    base.update(overrides)
    return RawCandidate(**base)


def test_all_eight_candidates_grounded(synthetic_corpus, strategy):
    raws = [_raw(a) for a in WORDS]
    accepted, rejections = ground_candidates(
        raws, synthetic_corpus, NEWS_DATE.isoformat(),
        min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
    )
    assert rejections == []
    assert {c.answer for c in accepted} == set(WORDS)
    groups = {c.answer: c.group for c in accepted}
    assert groups["MEDAL"] == "body_sports"
    assert groups["ACTOR"] == "body_entertainment"
    assert groups["RUPEE"] == "body_current_affairs"
    assert groups["MERGER"] == "stretch"
    assert groups["SINGER"] == groups["WICKET"] == groups["ALBUM"] == groups["LEAGUE"] == "headline"


def test_fabricated_quote_is_rejected(synthetic_corpus, strategy):
    raws = [_raw("SINGER", evidence_quote="This sentence never appeared anywhere in the article.")]
    accepted, rejections = ground_candidates(
        raws, synthetic_corpus, NEWS_DATE.isoformat(),
        min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
    )
    assert accepted == []
    assert rejections[0]["reason"] == "quote_not_verbatim"


def test_answer_not_in_quote_is_rejected(synthetic_corpus, strategy):
    # The quote is verbatim from the article, but it doesn't actually
    # mention the claimed answer.
    raws = [_raw("SINGER", answer="PODCAST", evidence_quote=WORDS["SINGER"]["title"])]
    accepted, rejections = ground_candidates(
        raws, synthetic_corpus, NEWS_DATE.isoformat(),
        min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
    )
    assert accepted == []
    assert rejections[0]["reason"] == "answer_not_in_quote"


def test_wrong_date_article_is_rejected(synthetic_corpus, strategy):
    raws = [_raw("SINGER")]
    accepted, rejections = ground_candidates(
        raws, synthetic_corpus, "2099-01-01",
        min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
    )
    assert accepted == []
    assert rejections[0]["reason"] == "wrong_date"


def test_unknown_article_id_is_rejected(synthetic_corpus, strategy):
    raws = [_raw("SINGER", article_id="does-not-exist")]
    accepted, rejections = ground_candidates(
        raws, synthetic_corpus, NEWS_DATE.isoformat(),
        min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
    )
    assert accepted == []
    assert rejections[0]["reason"] == "unknown_article_id"


def test_length_out_of_bounds_is_rejected(synthetic_corpus, strategy):
    # SINGER is 6 letters; ask for a 3-letter max so it must be rejected.
    accepted, rejections = ground_candidates(
        [_raw("SINGER")], synthetic_corpus, NEWS_DATE.isoformat(), min_len=3, max_len=3,
    )
    assert accepted == []
    assert rejections[0]["reason"] == "length_out_of_bounds"


def test_stoplist_word_is_rejected(synthetic_corpus, strategy):
    raw = RawCandidate(
        answer="ABOUT", display_form="About", article_id="ent-3",
        evidence_quote="The actor spoke about moving behind the camera for the first time.",
        why_newsworthy="n/a", answer_type="key_term",
    )
    accepted, rejections = ground_candidates(
        [raw], synthetic_corpus, NEWS_DATE.isoformat(), min_len=3, max_len=9,
    )
    assert accepted == []
    assert rejections[0]["reason"] == "stoplist_word"


def test_generic_word_answer_type_is_rejected(synthetic_corpus, strategy):
    raws = [_raw("SINGER", answer_type="generic_word")]
    accepted, rejections = ground_candidates(
        raws, synthetic_corpus, NEWS_DATE.isoformat(),
        min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
    )
    assert accepted == []
    assert rejections[0]["reason"] == "generic_word"


def test_visibility_classes_computed_correctly(synthetic_corpus):
    expectations = {
        "SINGER": "headline",
        "WICKET": "headline",
        "ALBUM": "headline",
        "LEAGUE": "headline",
        "MEDAL": "body_sports",
        "ACTOR": "body_entertainment",
        "RUPEE": "body_current_affairs",
        "MERGER": "stretch",
    }
    for answer, expected_group in expectations.items():
        assert classify_visibility(normalize_answer(answer), synthetic_corpus) == expected_group


def test_visibility_unresolved_for_unmentioned_answer(synthetic_corpus):
    assert classify_visibility(normalize_answer("ZEBRA"), synthetic_corpus) is None


def test_duplicate_answers_deduped_and_one_word_per_article(synthetic_corpus, strategy):
    raws = [_raw("SINGER"), _raw("SINGER")]
    accepted, rejections = ground_candidates(
        raws, synthetic_corpus, NEWS_DATE.isoformat(),
        min_len=strategy.answers.min_len, max_len=strategy.answers.max_len,
    )
    assert len(accepted) == 1
    assert rejections[0]["reason"] == "duplicate_answer"
