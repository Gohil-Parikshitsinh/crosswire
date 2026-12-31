from __future__ import annotations

import logging

logger = logging.getLogger("engine.news.tagger")

SECTION_TOPIC: dict[str, str] = {
    "sport": "sports",
    "football": "sports",
    "film": "entertainment",
    "music": "entertainment",
    "tv-and-radio": "entertainment",
    "culture": "entertainment",
    "stage": "entertainment",
    "games": "entertainment",
    "artanddesign": "entertainment",
    "politics": "current_affairs",
    "world": "current_affairs",
    "uk-news": "current_affairs",
    "us-news": "current_affairs",
    "australia-news": "current_affairs",
    "business": "current_affairs",
    "money": "current_affairs",
    "technology": "current_affairs",
    "global-development": "current_affairs",
    "law": "current_affairs",
    "environment": "current_affairs",
    "media": "current_affairs",
    "science": "other",
    "lifeandstyle": "other",
    "food": "other",
    "travel": "other",
    "fashion": "other",
    "books": "other",
    "education": "other",
    "society": "other",
}

_SPORT_SUBTOPIC_PATTERNS: tuple[tuple[str, str], ...] = (
    ("cricket", "cricket"),
    ("football", "football"),
    ("soccer", "football"),
    ("tennis", "tennis"),
    ("formulaone", "f1"),
    ("formula-one", "f1"),
    ("/f1", "f1"),
    ("rugby", "rugby"),
)

_ENTERTAINMENT_SECTION_SUBTOPIC: dict[str, str] = {
    "film": "film",
    "music": "music",
    "tv-and-radio": "tv",
    "culture": "other_ent",
    "stage": "other_ent",
    "games": "other_ent",
    "artanddesign": "other_ent",
}

_CURRENT_AFFAIRS_SECTION_SUBTOPIC: dict[str, str] = {
    "politics": "politics",
    "business": "business",
    "money": "business",
    "technology": "tech",
    "world": "world",
    "uk-news": "world",
    "us-news": "world",
    "australia-news": "world",
    "global-development": "world",
    "law": "other_ca",
    "environment": "other_ca",
    "media": "other_ca",
}

_seen_unknown_sections: set[str] = set()


def reset_unknown_section_log() -> None:
    """Clear the per-run memory of unknown sections already logged."""
    _seen_unknown_sections.clear()


def _tag_ids(tags: list[dict] | None) -> list[str]:
    return [t.get("id", "") for t in (tags or [])]


def classify(section_id: str, tags: list[dict] | None = None) -> tuple[str, str, str]:
    """Return (topic, subtopic, tag_source) for an article's section/tags.

    tag_source is always "section": classification is driven by the Guardian
    sectionId, with tags used only to refine sport/entertainment subtopics
    and to catch sport/* tagged articles filed under a non-sport section.
    """
    tag_ids = [t.lower() for t in _tag_ids(tags)]
    sec = section_id.lower()

    if sec in ("sport", "football") or any(t.startswith("sport/") for t in tag_ids):
        topic = "sports"
    else:
        topic = SECTION_TOPIC.get(sec)
        if topic is None:
            if sec not in _seen_unknown_sections:
                _seen_unknown_sections.add(sec)
                logger.warning("Unknown Guardian section %r, tagging as 'other'", section_id)
            topic = "other"

    if topic == "sports":
        subtopic = "other_sport"
        haystack = tag_ids + [sec]
        for needle, name in _SPORT_SUBTOPIC_PATTERNS:
            if any(needle in h for h in haystack):
                subtopic = name
                break
    elif topic == "entertainment":
        if any("celebrity" in t for t in tag_ids):
            subtopic = "celebrity"
        else:
            subtopic = _ENTERTAINMENT_SECTION_SUBTOPIC.get(sec, "other_ent")
    elif topic == "current_affairs":
        subtopic = _CURRENT_AFFAIRS_SECTION_SUBTOPIC.get(sec, "other_ca")
    else:
        subtopic = sec

    return topic, subtopic, "section"
