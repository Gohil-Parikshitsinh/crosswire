from datetime import date

import httpx
import pytest

from engine.news import fetch_guardian


def _sequence_transport(responses):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        idx = min(calls["n"], len(responses) - 1)
        calls["n"] += 1
        return responses[idx]

    return httpx.MockTransport(handler), calls


def _ok_page(pages=1, results=None):
    return httpx.Response(
        200, json={"response": {"status": "ok", "pages": pages, "results": results or []}}
    )


def test_redact_hides_api_key():
    text = "https://content.guardianapis.com/search?q=x&api-key=SECRET"
    assert fetch_guardian.redact(text) == "https://content.guardianapis.com/search?q=x&api-key=***"


def test_redact_handles_multiple_occurrences():
    text = "first api-key=AAA then retry api-key=BBB"
    assert fetch_guardian.redact(text) == "first api-key=*** then retry api-key=***"


def test_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("GUARDIAN_API_KEY", raising=False)
    with pytest.raises(fetch_guardian.GuardianKeyMissingError):
        fetch_guardian.get_api_key()


def test_fetch_day_pages_paginates_and_caches(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    item1 = {"id": "a"}
    item2 = {"id": "b"}
    responses = [_ok_page(pages=2, results=[item1]), _ok_page(pages=2, results=[item2])]
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="testkey", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )

    pages = client.fetch_day_pages(date(2026, 12, 24))
    assert len(pages) == 2
    assert calls["n"] == 2
    assert client.stats.api_calls == 2

    # A second call for the same date must be served entirely from cache.
    pages_again = client.fetch_day_pages(date(2026, 12, 24))
    assert len(pages_again) == 2
    assert calls["n"] == 2
    assert client.stats.api_calls == 2


def test_refresh_bypasses_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    responses = [_ok_page(pages=1), _ok_page(pages=1)]
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="testkey", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    client.fetch_day_pages(date(2026, 12, 24))
    assert calls["n"] == 1
    client.fetch_day_pages(date(2026, 12, 24), refresh=True)
    assert calls["n"] == 2


def test_401_raises_auth_error_without_retry(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    responses = [httpx.Response(401, text="unauthorized")]
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="bad", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    with pytest.raises(fetch_guardian.GuardianAuthError):
        client.fetch_day_pages(date(2026, 12, 24))
    assert calls["n"] == 1


def test_403_also_raises_auth_error(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    responses = [httpx.Response(403, text="forbidden")]
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="bad", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    with pytest.raises(fetch_guardian.GuardianAuthError):
        client.fetch_day_pages(date(2026, 12, 24))
    assert calls["n"] == 1


def test_429_then_success_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    responses = [
        httpx.Response(429, headers={"Retry-After": "0"}, text="slow down"),
        _ok_page(pages=1),
    ]
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="k", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    pages = client.fetch_day_pages(date(2026, 12, 24))
    assert calls["n"] == 2
    assert len(pages) == 1


def test_503_then_success_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    responses = [
        httpx.Response(503, text="service unavailable"),
        _ok_page(pages=1, results=[{"id": "a"}]),
    ]
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="k", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    pages = client.fetch_day_pages(date(2026, 12, 24))
    assert calls["n"] == 2
    assert pages[0]["response"]["results"] == [{"id": "a"}]


def test_500_exhausts_retries_and_redacts_key(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    responses = [httpx.Response(500, text="boom api-key=SECRETVALUE")] * 3
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="k", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    with pytest.raises(fetch_guardian.GuardianAPIError) as excinfo:
        client.fetch_day_pages(date(2026, 12, 24))
    assert calls["n"] == fetch_guardian.MAX_RETRIES
    assert "SECRETVALUE" not in str(excinfo.value)
    assert "api-key=***" in str(excinfo.value)


def test_rate_limit_headers_are_captured(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    resp = httpx.Response(
        200,
        headers={"X-RateLimit-Remaining-day": "4321", "X-RateLimit-Limit-day": "5000"},
        json={"response": {"status": "ok", "pages": 1, "results": []}},
    )
    transport, _ = _sequence_transport([resp])
    client = fetch_guardian.GuardianClient(
        api_key="k", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    client.fetch_day_pages(date(2026, 12, 24))
    assert client.remaining_quota() == "4321"


def test_throttle_sleeps_for_remaining_interval(monkeypatch):
    times = iter([100.2])
    monkeypatch.setattr(fetch_guardian.time, "monotonic", lambda: next(times))
    sleeps = []
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: sleeps.append(s))

    client = fetch_guardian.GuardianClient.__new__(fetch_guardian.GuardianClient)
    client._last_call_ts = 100.0
    client._throttle()
    assert sleeps == [pytest.approx(fetch_guardian.MIN_INTERVAL_SECONDS - 0.2, abs=1e-9)]


def test_corrupt_cache_page_is_ignored_and_refetched(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    day_cache_dir = tmp_path / "2026-12-24"
    day_cache_dir.mkdir(parents=True)
    (day_cache_dir / "page-1.json").write_text("{not valid json at all", encoding="utf-8")

    responses = [_ok_page(pages=1, results=[{"id": "fresh"}])]
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="k", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    pages = client.fetch_day_pages(date(2026, 12, 24))
    assert calls["n"] == 1
    assert pages[0]["response"]["results"] == [{"id": "fresh"}]


def test_empty_cache_page_file_is_ignored_and_refetched(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: None)
    day_cache_dir = tmp_path / "2026-12-24"
    day_cache_dir.mkdir(parents=True)
    (day_cache_dir / "page-1.json").write_text("", encoding="utf-8")

    responses = [_ok_page(pages=1, results=[])]
    transport, calls = _sequence_transport(responses)
    client = fetch_guardian.GuardianClient(
        api_key="k", cache_dir=tmp_path, client=httpx.Client(transport=transport, timeout=10)
    )
    client.fetch_day_pages(date(2026, 12, 24))
    assert calls["n"] == 1


def test_throttle_no_sleep_when_interval_already_elapsed(monkeypatch):
    times = iter([105.0])
    monkeypatch.setattr(fetch_guardian.time, "monotonic", lambda: next(times))
    sleeps = []
    monkeypatch.setattr(fetch_guardian.time, "sleep", lambda s: sleeps.append(s))

    client = fetch_guardian.GuardianClient.__new__(fetch_guardian.GuardianClient)
    client._last_call_ts = 100.0
    client._throttle()
    assert sleeps == []
