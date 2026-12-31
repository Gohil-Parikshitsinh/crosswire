from __future__ import annotations

PERSONAS: dict[str, dict] = {
    "sports_fan": {"topics": ["sports"], "miss_limit": 3},
    "entertainment_fan": {"topics": ["entertainment"], "miss_limit": 4},
    "current_affairs_fan": {"topics": ["current_affairs"], "miss_limit": 6},
}

# Fixed, deterministic order in which play_all() runs the three personas.
PERSONA_ORDER: list[str] = list(PERSONAS.keys())


def topics_for(persona: str) -> list[str]:
    return PERSONAS[persona]["topics"]


def miss_limit_for(persona: str) -> int:
    return PERSONAS[persona]["miss_limit"]
