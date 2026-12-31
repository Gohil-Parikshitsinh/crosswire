"""Internal exceptions shared by the provider modules and client.

These are implementation details (not part of the public engine.llm.client
interface) used to route retry/fallback decisions.
"""
from __future__ import annotations


class RateLimited(Exception):
    """The provider returned HTTP 429."""

    def __init__(self, retry_after: float | None = None):
        self.retry_after = retry_after
        super().__init__(f"rate limited, retry_after={retry_after}")


class ServiceUnavailable(Exception):
    """The provider returned HTTP 503 (e.g. Gemini's free-tier capacity
    errors). Treated the same as a 429 for retry purposes, just without a
    Retry-After header to honour."""


class ProviderHTTPError(Exception):
    """Any other non-2xx HTTP response from a provider."""

    def __init__(self, status_code: int, provider: str):
        self.status_code = status_code
        self.provider = provider
        super().__init__(f"{provider} HTTP {status_code}")


class MalformedJSON(Exception):
    """The response could not be parsed as JSON matching the schema."""
