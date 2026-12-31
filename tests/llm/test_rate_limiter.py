import pytest

from engine.llm.rate_limiter import DailyQuotaExceeded, RateLimiter


def test_rpm_limiting_sleeps_until_window_clears(tmp_path):
    clock = {"t": 0.0}
    sleeps: list[float] = []

    def now_fn():
        return clock["t"]

    def sleep_fn(seconds):
        sleeps.append(seconds)
        clock["t"] += seconds

    limiter = RateLimiter(usage_dir=tmp_path, now_fn=now_fn)
    for _ in range(3):
        limiter.throttle("m", rpm=3, tpm=None, estimated_tokens=10, sleep_fn=sleep_fn)
    assert sleeps == []  # first 3 calls fit within the limit, no sleep needed

    limiter.throttle("m", rpm=3, tpm=None, estimated_tokens=10, sleep_fn=sleep_fn)
    assert len(sleeps) == 1
    assert sleeps[0] > 0


def test_tpm_limiting_sleeps_when_tokens_would_exceed_budget(tmp_path):
    clock = {"t": 0.0}
    sleeps: list[float] = []

    def now_fn():
        return clock["t"]

    def sleep_fn(seconds):
        sleeps.append(seconds)
        clock["t"] += seconds

    limiter = RateLimiter(usage_dir=tmp_path, now_fn=now_fn)
    limiter.throttle("m", rpm=None, tpm=100, estimated_tokens=60, sleep_fn=sleep_fn)
    assert sleeps == []
    limiter.throttle("m", rpm=None, tpm=100, estimated_tokens=60, sleep_fn=sleep_fn)
    assert len(sleeps) == 1


def test_rpm_window_frees_up_after_enough_simulated_time(tmp_path):
    clock = {"t": 0.0}

    def now_fn():
        return clock["t"]

    def sleep_fn(seconds):
        clock["t"] += seconds

    limiter = RateLimiter(usage_dir=tmp_path, now_fn=now_fn)
    limiter.throttle("m", rpm=1, tpm=None, estimated_tokens=1, sleep_fn=sleep_fn)
    limiter.throttle("m", rpm=1, tpm=None, estimated_tokens=1, sleep_fn=sleep_fn)
    assert clock["t"] >= 60.0


def test_daily_request_quota_raises_once_rpd_reached(tmp_path):
    limiter = RateLimiter(usage_dir=tmp_path)
    limiter.record_usage("m", tokens_used=5)
    limiter.record_usage("m", tokens_used=5)
    with pytest.raises(DailyQuotaExceeded):
        limiter.ensure_daily_capacity("m", rpd=2, tpd=None, estimated_tokens=1)


def test_daily_token_quota_raises_once_tpd_would_be_exceeded(tmp_path):
    limiter = RateLimiter(usage_dir=tmp_path)
    limiter.record_usage("m", tokens_used=90)
    with pytest.raises(DailyQuotaExceeded):
        limiter.ensure_daily_capacity("m", rpd=None, tpd=100, estimated_tokens=20)


def test_daily_usage_persists_across_limiter_instances(tmp_path):
    limiter1 = RateLimiter(usage_dir=tmp_path)
    limiter1.record_usage("m", tokens_used=42)

    limiter2 = RateLimiter(usage_dir=tmp_path)
    requests, tokens = limiter2.daily_usage("m")
    assert requests == 1
    assert tokens == 42


def test_corrupt_usage_file_is_ignored_not_crashed_on(tmp_path):
    from engine.llm.rate_limiter import today_str

    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / f"{today_str()}.json").write_text("{not valid json", encoding="utf-8")

    limiter = RateLimiter(usage_dir=tmp_path)
    requests, tokens = limiter.daily_usage("m")
    assert (requests, tokens) == (0, 0)
    # Still fully usable afterwards -- a corrupt file isn't fatal.
    limiter.record_usage("m", tokens_used=5)
    assert limiter.daily_usage("m") == (1, 5)


def test_usage_file_holding_a_json_list_is_treated_as_empty(tmp_path):
    from engine.llm.rate_limiter import today_str

    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / f"{today_str()}.json").write_text("[1, 2, 3]", encoding="utf-8")

    limiter = RateLimiter(usage_dir=tmp_path)
    assert limiter.daily_usage("m") == (0, 0)
