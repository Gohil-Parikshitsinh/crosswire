import hashlib

from engine.player.prompts import DEFAULT_PROMPT_PATH, get_prompt_version, get_sections


def test_prompt_version_is_sha256_prefix_of_file():
    expected = hashlib.sha256(DEFAULT_PROMPT_PATH.read_bytes()).hexdigest()[:12]
    assert get_prompt_version() == expected
    assert len(get_prompt_version()) == 12


def test_all_four_sections_present():
    sections = get_sections()
    assert set(sections) == {"triage.system", "triage.user", "guess.system", "guess.user"}
    for text in sections.values():
        assert text.strip()
