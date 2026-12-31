from __future__ import annotations


class CreatorError(Exception):
    """Raised when the creator cannot assemble a valid, fair puzzle from the
    day's news, even after walking the full fallback ladder."""
