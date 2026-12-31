from engine.llm import cache


def test_compute_key_is_stable_for_identical_inputs():
    k1 = cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "user", None, 7, {}, "v1")
    k2 = cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "user", None, 7, {}, "v1")
    assert k1 == k2


def test_compute_key_changes_when_any_input_changes():
    base = cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "user", None, 7, {}, "v1")
    variants = [
        cache.compute_key("groq", "gemini-3.1-flash-lite", "sys", "user", None, 7, {}, "v1"),
        cache.compute_key("gemini", "gemini-3.8-flash", "sys", "user", None, 7, {}, "v1"),
        cache.compute_key("gemini", "gemini-3.1-flash-lite", "other", "user", None, 7, {}, "v1"),
        cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "other", None, 7, {}, "v1"),
        cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "user", {"type": "object"}, 7, {}, "v1"),
        cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "user", None, 8, {}, "v1"),
        cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "user", None, 7, {"temperature": 0}, "v1"),
        cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "user", None, 7, {}, "v2"),
    ]
    assert len(set(variants)) == len(variants)
    assert base not in variants


def test_save_then_load_round_trips():
    key = cache.compute_key("gemini", "gemini-3.1-flash-lite", "sys", "user", None, 7, {}, "")
    cache.save(key, "gemini-3.1-flash-lite", "hello", {"a": 1}, {"input": 3, "output": 2})
    entry = cache.load(key)
    assert entry["model"] == "gemini-3.1-flash-lite"
    assert entry["response_text"] == "hello"
    assert entry["data"] == {"a": 1}
    assert entry["tokens"] == {"input": 3, "output": 2}


def test_load_missing_key_returns_none():
    assert cache.load("does-not-exist") is None


def test_cache_file_never_stores_system_or_user_text():
    key = cache.compute_key("gemini", "gemini-3.1-flash-lite", "top secret system", "top secret user", None, 7, {}, "")
    cache.save(key, "gemini-3.1-flash-lite", "response", None, {"input": 1, "output": 1})
    raw = (cache.CACHE_DIR / f"{key}.json").read_text()
    assert "top secret system" not in raw
    assert "top secret user" not in raw


def test_corrupt_cache_file_is_ignored_not_crashed_on():
    key = "deadbeef"
    cache.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (cache.CACHE_DIR / f"{key}.json").write_text("{not valid json at all", encoding="utf-8")
    assert cache.load(key) is None


def test_empty_cache_file_is_ignored_not_crashed_on():
    key = "emptyfile"
    cache.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (cache.CACHE_DIR / f"{key}.json").write_text("", encoding="utf-8")
    assert cache.load(key) is None
