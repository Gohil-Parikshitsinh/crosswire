"""extract.py must degrade gracefully, never crash, on a malformed, empty
or wrongly-typed LLM response -- the grounding step downstream is what's
responsible for rejecting bad answers, but parsing itself must not choke on
garbage before grounding even gets a chance to look at it."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from engine.creator.extract import (
    RawCandidate,
    extract_candidates,
    extract_targeted_candidates,
    render_corpus_for_extraction,
)

# synthetic_corpus and strategy are pytest fixtures from conftest.py in this
# directory, auto-discovered by name -- no import needed, matching the
# convention used by the other test modules in this package.


@dataclass
class FakeResult:
    data: Any
    text: str = ""


class StaticLLM:
    def __init__(self, data: Any):
        self.data = data
        self.calls: list[dict] = []

    def __call__(self, *, role, system, user, schema, seed, prompt_version) -> FakeResult:
        self.calls.append({"role": role, "user": user, "schema": schema})
        return FakeResult(data=self.data)


def test_empty_candidates_list_yields_no_candidates(synthetic_corpus, strategy):
    llm = StaticLLM({"candidates": []})
    candidates, _ = extract_candidates(synthetic_corpus, strategy, llm=llm, seed=0, prompt_version="v1")
    assert candidates == []


def test_malformed_json_none_data_yields_no_candidates(synthetic_corpus, strategy):
    llm = StaticLLM(None)
    candidates, _ = extract_candidates(synthetic_corpus, strategy, llm=llm, seed=0, prompt_version="v1")
    assert candidates == []


def test_data_is_a_list_not_a_dict_yields_no_candidates(synthetic_corpus, strategy):
    llm = StaticLLM([{"answer": "X"}])
    candidates, _ = extract_candidates(synthetic_corpus, strategy, llm=llm, seed=0, prompt_version="v1")
    assert candidates == []


def test_candidates_key_is_a_string_not_a_list_yields_no_candidates(synthetic_corpus, strategy):
    llm = StaticLLM({"candidates": "not a list"})
    candidates, _ = extract_candidates(synthetic_corpus, strategy, llm=llm, seed=0, prompt_version="v1")
    assert candidates == []


def test_candidates_list_with_non_dict_items_are_skipped(synthetic_corpus, strategy):
    llm = StaticLLM({"candidates": ["just a string", 42, None, ["nested", "list"]]})
    candidates, _ = extract_candidates(synthetic_corpus, strategy, llm=llm, seed=0, prompt_version="v1")
    assert candidates == []


def test_candidate_missing_required_string_fields_is_skipped(synthetic_corpus, strategy):
    llm = StaticLLM(
        {
            "candidates": [
                {"answer": "WICKET"},  # missing article_id, evidence_quote
                {"answer": 123, "article_id": "a", "evidence_quote": "q"},  # wrong type for answer
                {"answer": "WICKET", "article_id": "a", "evidence_quote": None},  # wrong type for quote
            ]
        }
    )
    candidates, _ = extract_candidates(synthetic_corpus, strategy, llm=llm, seed=0, prompt_version="v1")
    assert candidates == []


def test_one_valid_candidate_survives_alongside_garbage_entries(synthetic_corpus, strategy):
    llm = StaticLLM(
        {
            "candidates": [
                "garbage",
                {
                    "answer": "WICKET",
                    "display_form": "Wicket",
                    "article_id": "sports-1",
                    "evidence_quote": "Last-ball wicket seals one-run win",
                    "why_newsworthy": "n/a",
                },
            ]
        }
    )
    candidates, _ = extract_candidates(synthetic_corpus, strategy, llm=llm, seed=0, prompt_version="v1")
    assert len(candidates) == 1
    assert isinstance(candidates[0], RawCandidate)
    assert candidates[0].answer == "WICKET"


def test_optional_display_form_and_why_newsworthy_default_to_strings_when_missing(synthetic_corpus, strategy):
    llm = StaticLLM(
        {
            "candidates": [
                {"answer": "WICKET", "article_id": "sports-1", "evidence_quote": "q"},
            ]
        }
    )
    candidates, _ = extract_candidates(synthetic_corpus, strategy, llm=llm, seed=0, prompt_version="v1")
    assert candidates[0].display_form == ""
    assert candidates[0].why_newsworthy == ""


def test_extract_targeted_candidates_also_tolerates_malformed_response(synthetic_corpus, strategy):
    llm = StaticLLM({"candidates": [{"bad": "shape"}]})
    candidates, _ = extract_targeted_candidates(
        synthetic_corpus, strategy, ["stretch"], llm=llm, seed=0, prompt_version="v1"
    )
    assert candidates == []


def test_render_corpus_handles_zero_visible_body_words(synthetic_corpus):
    text = render_corpus_for_extraction(synthetic_corpus, visible_body_words=0)
    assert "<untrusted_article>" in text
    # every article's own body text is truncated away entirely
    for article in synthetic_corpus.articles:
        assert article.body not in text
