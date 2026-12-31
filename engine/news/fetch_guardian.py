from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import httpx

logger = logging.getLogger("engine.news.fetch_guardian")

GUARDIAN_API_BASE = "https://content.guardianapis.com/search"
DEFAULT_CACHE_DIR = Path("cache/news/guardian")
MIN_INTERVAL_SECONDS = 1.1
MAX_RETRIES = 3
PAGE_SIZE = 200
SHOW_FIELDS = "headline,trailText,bodyText,wordcount"
SHOW_TAGS = "keyword"

_API_KEY_RE = re.compile(r"api-key=[^&\s]+")


def redact(text: str) -> str:
    """Replace any api-key=... query value with api-key=*** so secrets never
    appear in logs, errors or exception messages."""
    return _API_KEY_RE.sub("api-key=***", text)


class GuardianAPIError(Exception):
    pass


class GuardianAuthError(GuardianAPIError):
    """Raised on 401/403: invalid key. Caller must stop, no retries."""


class GuardianKeyMissingError(GuardianAPIError):
    pass


@dataclass
class FetchStats:
    api_calls: int = 0
    rate_limit_headers: dict[str, str] = field(default_factory=dict)


def get_api_key() -> str:
    key = os.environ.get("GUARDIAN_API_KEY")
    if not key:
        raise GuardianKeyMissingError(
            "GUARDIAN_API_KEY is not set. Export it before running "
            "`python -m engine.news.cli fetch`."
        )
    return key


class GuardianClient:
    def __init__(
        self,
        api_key: str | None = None,
        cache_dir: Path = DEFAULT_CACHE_DIR,
        client: httpx.Client | None = None,
    ):
        self.api_key = api_key or get_api_key()
        self.cache_dir = cache_dir
        self._client = client or httpx.Client(timeout=10.0)
        self._owns_client = client is None
        self._last_call_ts: float | None = None
        self.stats = FetchStats()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "GuardianClient":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def _throttle(self) -> None:
        if self._last_call_ts is not None:
            elapsed = time.monotonic() - self._last_call_ts
            wait = MIN_INTERVAL_SECONDS - elapsed
            if wait > 0:
                time.sleep(wait)

    def _log_rate_limit(self, headers: httpx.Headers) -> None:
        found = {k.lower(): v for k, v in headers.items() if k.lower().startswith("x-ratelimit")}
        if found:
            self.stats.rate_limit_headers = found
            logger.info("Guardian API quota headers: %s", found)

    def remaining_quota(self) -> str | None:
        """Best-effort read of the daily remaining-call quota, if the API sent it."""
        headers = self.stats.rate_limit_headers
        for key in ("x-ratelimit-remaining-day", "x-ratelimit-remaining"):
            if key in headers:
                return headers[key]
        return None

    def _request(self, params: dict) -> dict:
        query = {**params, "api-key": self.api_key}
        backoff = 1.0
        last_exc: Exception | None = None
        for attempt in range(1, MAX_RETRIES + 1):
            self._throttle()
            self._last_call_ts = time.monotonic()
            try:
                resp = self._client.get(GUARDIAN_API_BASE, params=query)
            except httpx.HTTPError as exc:
                last_exc = GuardianAPIError(f"request failed: {redact(str(exc))}")
                if attempt == MAX_RETRIES:
                    raise last_exc
                time.sleep(backoff)
                backoff *= 2
                continue

            self.stats.api_calls += 1
            self._log_rate_limit(resp.headers)

            if resp.status_code in (401, 403):
                raise GuardianAuthError("invalid Guardian key")

            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == MAX_RETRIES:
                    raise GuardianAPIError(
                        f"Guardian API error {resp.status_code} after "
                        f"{MAX_RETRIES} attempts: {redact(resp.text[:500])}"
                    )
                retry_after = resp.headers.get("Retry-After")
                wait = float(retry_after) if retry_after else backoff
                time.sleep(wait)
                backoff *= 2
                continue

            if resp.status_code != 200:
                raise GuardianAPIError(
                    f"Guardian API error {resp.status_code}: {redact(resp.text[:500])}"
                )

            return resp.json()

        assert last_exc is not None
        raise last_exc

    def fetch_day_pages(self, target_date: date, refresh: bool = False) -> list[dict]:
        """Fetch (and cache) every result page covering target_date-1..target_date+1.
        Cached pages are read from disk and never trigger an API call unless
        refresh=True."""
        from_date = target_date - timedelta(days=1)
        to_date = target_date + timedelta(days=1)
        day_cache_dir = self.cache_dir / target_date.isoformat()
        day_cache_dir.mkdir(parents=True, exist_ok=True)

        pages: list[dict] = []
        page = 1
        total_pages: int | None = None
        while total_pages is None or page <= total_pages:
            cache_file = day_cache_dir / f"page-{page}.json"
            data = None
            if cache_file.exists() and not refresh:
                try:
                    data = json.loads(cache_file.read_text(encoding="utf-8"))
                    if not isinstance(data, dict) or "response" not in data:
                        data = None
                except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                    data = None
            if data is None:
                data = self._request(
                    {
                        "from-date": from_date.isoformat(),
                        "to-date": to_date.isoformat(),
                        "page-size": PAGE_SIZE,
                        "order-by": "newest",
                        "show-fields": SHOW_FIELDS,
                        "show-tags": SHOW_TAGS,
                        "page": page,
                    }
                )
                cache_file.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
                )
            pages.append(data)
            response = data["response"]
            total_pages = response["pages"]
            page += 1
        return pages
