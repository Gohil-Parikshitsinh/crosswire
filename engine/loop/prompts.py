"""Loads '## section.name' headed blocks from prompts/loop/reflect_v1.md,
the same convention engine.creator.prompts uses for its own prompt file.
"""
from __future__ import annotations

import functools
import hashlib
import re
from pathlib import Path

DEFAULT_PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "loop" / "reflect_v1.md"

_SECTION_RE = re.compile(r"^##\s+(\S+)\s*$", re.MULTILINE)


def load_sections(path: Path = DEFAULT_PROMPT_PATH) -> dict[str, str]:
    content = path.read_text(encoding="utf-8")
    matches = list(_SECTION_RE.finditer(content))
    sections: dict[str, str] = {}
    for i, m in enumerate(matches):
        name = m.group(1)
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        sections[name] = content[start:end].strip("\n")
    return sections


@functools.lru_cache(maxsize=None)
def get_sections(path: Path = DEFAULT_PROMPT_PATH) -> dict[str, str]:
    return load_sections(path)


@functools.lru_cache(maxsize=None)
def get_prompt_version(path: Path = DEFAULT_PROMPT_PATH) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
