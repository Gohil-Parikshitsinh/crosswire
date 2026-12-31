"""Per-model request/token-per-minute throttling plus a daily counter that
survives process restarts (persisted under cache/llm/usage/<PT-date>.json,
since quotas reset at midnight America/Los_Angeles).
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from engine.llm.config import PT_TIMEZONE

PT = ZoneInfo(PT_TIMEZONE)

USAGE_DIR = Path(os.environ.get("CROSSWIRE_LLM_CACHE_DIR", "cache/llm")) / "usage"


class DailyQuotaExceeded(Exception):
    def __init__(self, model: str):
        self.model = model
        super().__init__(f"daily quota exceeded for {model}")


def now_pt(now_fn=time.time) -> datetime:
    return datetime.fromtimestamp(now_fn(), tz=PT)


def today_str(now_fn=time.time) -> str:
    return now_pt(now_fn).strftime("%Y-%m-%d")


def next_midnight_pt(now_fn=time.time) -> datetime:
    today = now_pt(now_fn)
    tomorrow = (today + timedelta(days=1)).date()
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=PT)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class RateLimiter:
    """Not thread-safe; crosswire's agents call LLMs one at a time."""

    def __init__(self, usage_dir: Path | None = None, now_fn=time.time):
        self.usage_dir = usage_dir or USAGE_DIR
        self.now_fn = now_fn
        self._windows: dict[str, list[tuple[float, int]]] = {}
        self._day_cache: tuple[str, dict] | None = None

    def _usage_path(self, day: str) -> Path:
        return self.usage_dir / f"{day}.json"

    def _load_day(self) -> dict:
        day = today_str(self.now_fn)
        if self._day_cache is not None and self._day_cache[0] == day:
            return self._day_cache[1]
        path = self._usage_path(day)
        data: dict = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    data = {}
            except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                data = {}
        self._day_cache = (day, data)
        return data

    def _save_day(self, data: dict) -> None:
        day = today_str(self.now_fn)
        self.usage_dir.mkdir(parents=True, exist_ok=True)
        path = self._usage_path(day)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, sort_keys=True, indent=2), encoding="utf-8")
        tmp.replace(path)
        self._day_cache = (day, data)

    def daily_usage(self, model_id: str) -> tuple[int, int]:
        entry = self._load_day().get(model_id, {"requests": 0, "tokens": 0})
        return entry["requests"], entry["tokens"]

    def ensure_daily_capacity(
        self, model_id: str, rpd: int | None, tpd: int | None, estimated_tokens: int
    ) -> None:
        requests, tokens = self.daily_usage(model_id)
        if rpd is not None and requests >= rpd:
            raise DailyQuotaExceeded(model_id)
        if tpd is not None and tokens + estimated_tokens > tpd:
            raise DailyQuotaExceeded(model_id)

    def record_usage(self, model_id: str, tokens_used: int) -> None:
        data = self._load_day()
        entry = data.setdefault(model_id, {"requests": 0, "tokens": 0})
        entry["requests"] += 1
        entry["tokens"] += tokens_used
        self._save_day(data)

    def throttle(
        self,
        model_id: str,
        rpm: int | None,
        tpm: int | None,
        estimated_tokens: int,
        sleep_fn=time.sleep,
    ) -> None:
        window = self._windows.setdefault(model_id, [])
        while True:
            now = self.now_fn()
            cutoff = now - 60.0
            while window and window[0][0] < cutoff:
                window.pop(0)
            req_count = len(window)
            tok_count = sum(t for _, t in window)
            exceeds_rpm = rpm is not None and req_count >= rpm
            exceeds_tpm = tpm is not None and tok_count + estimated_tokens > tpm
            if (exceeds_rpm or exceeds_tpm) and window:
                wait = window[0][0] + 60.0 - now
                if wait > 0:
                    sleep_fn(wait)
                    continue
            break
        window.append((self.now_fn(), estimated_tokens))


_default_limiter: RateLimiter | None = None


def get_rate_limiter() -> RateLimiter:
    global _default_limiter
    if _default_limiter is None:
        _default_limiter = RateLimiter()
    return _default_limiter


def reset_rate_limiter() -> None:
    """Test hook: force get_rate_limiter() to build a fresh instance."""
    global _default_limiter
    _default_limiter = None
