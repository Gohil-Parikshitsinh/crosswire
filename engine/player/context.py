from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from engine.llm.config import MODELS, ROLES
from engine.news.models import DayCorpus

from .personas import topics_for

# Exported so the creator session can match the player's own truncation.
VISIBLE_BODY_WORDS = 250

CHARS_PER_TOKEN = 4
SHRINK_STEP_WORDS = 25

# This module's own char/4 estimator undercounts a real tokenizer's count
# by roughly 30% in practice, so the default budget leaves wide headroom
# under the configured player model's own tokens-per-minute cap rather
# than hardcoding a number tuned for whichever model happened to be
# primary at the time -- a stale hardcoded cap is exactly what silently
# truncated a high-article-count persona's own-topic bodies to zero words
# after the player's primary model was switched (see context_mod tests).
_TPM_SAFETY_FRACTION = 0.5
_FALLBACK_MAX_TOKENS = 11000


def _player_model_tpm() -> int | None:
    role_cfg = ROLES.get("player")
    if role_cfg is None:
        return None
    spec = MODELS.get(role_cfg.primary)
    return spec.tpm if spec is not None else None


def compute_default_max_tokens(
    player_model_tpm: int | None,
    safety_fraction: float = _TPM_SAFETY_FRACTION,
    fallback: int = _FALLBACK_MAX_TOKENS,
) -> int:
    if player_model_tpm is None:
        return fallback
    return int(player_model_tpm * safety_fraction)


MAX_TOKENS_DEFAULT = compute_default_max_tokens(_player_model_tpm())

_UNTRUSTED_TAG_RE = re.compile(r"<\s*/?\s*untrusted_article[^>]*>", re.IGNORECASE)


@dataclass(frozen=True)
class PersonaContext:
    text: str
    context_sha256: str
    token_estimate: int
    visible_body_words: int


def _strip_forged_tags(text: str) -> str:
    """Remove any literal <untrusted_article> markers found inside source
    text, so article content can never forge the boundary that wraps it."""
    return _UNTRUSTED_TAG_RE.sub("", text)


def _wrap_untrusted(label: str, body: str) -> str:
    return f"<untrusted_article>\n{label}\n{body}\n</untrusted_article>"


def _truncate_words(text: str, n: int) -> str:
    if n <= 0:
        return ""
    words = text.split()
    if len(words) <= n:
        return text
    return " ".join(words[:n])


def estimate_tokens(text: str) -> int:
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def _render(corpus: DayCorpus, persona: str, visible_body_words: int) -> str:
    topics = set(topics_for(persona))
    articles = sorted(corpus.articles, key=lambda a: a.id)

    lines: list[str] = ["HEADLINES:"]
    for a in articles:
        title = _strip_forged_tags(a.title)
        lines.append(_wrap_untrusted(f"id={a.id}", title))

    lines.append("")
    lines.append("FULL ARTICLES (your topic):")
    for a in articles:
        if a.topic not in topics:
            continue
        title = _strip_forged_tags(a.title)
        body = _truncate_words(_strip_forged_tags(a.body), visible_body_words)
        lines.append(_wrap_untrusted(f"id={a.id} title={title}", body))

    return "\n".join(lines)


def build_context(
    corpus: DayCorpus,
    persona: str,
    visible_body_words: int = VISIBLE_BODY_WORDS,
    max_tokens: int = MAX_TOKENS_DEFAULT,
) -> PersonaContext:
    """Build a persona's news context: all headlines of the day, plus full
    (truncated) bodies for articles on the persona's own topic. Shrinks
    visible_body_words step by step if the estimated token count is over
    budget; headlines are never dropped."""
    body_words = visible_body_words
    text = _render(corpus, persona, body_words)
    tokens = estimate_tokens(text)

    while tokens > max_tokens and body_words > 0:
        body_words = max(0, body_words - SHRINK_STEP_WORDS)
        text = _render(corpus, persona, body_words)
        tokens = estimate_tokens(text)

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return PersonaContext(
        text=text,
        context_sha256=digest,
        token_estimate=tokens,
        visible_body_words=body_words,
    )
