from __future__ import annotations

from typing import Callable


def resolve_llm(llm: Callable | None) -> Callable:
    """Return the given llm callable, or lazily load the real default.

    engine.llm is being built by a parallel session, so it is imported here
    -- inside the function, not at module load time -- and only when no
    fake llm was supplied. Tests always pass a fake llm, so this path never
    executes under test.
    """
    if llm is not None:
        return llm
    from engine.llm.client import call_llm

    return call_llm
