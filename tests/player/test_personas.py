from engine.player.personas import PERSONA_ORDER, PERSONAS, miss_limit_for, topics_for


def test_persona_order_is_fixed():
    assert PERSONA_ORDER == ["sports_fan", "entertainment_fan", "current_affairs_fan"]


def test_topics_and_limits():
    assert topics_for("sports_fan") == ["sports"]
    assert miss_limit_for("sports_fan") == 3
    assert topics_for("entertainment_fan") == ["entertainment"]
    assert miss_limit_for("entertainment_fan") == 4
    assert topics_for("current_affairs_fan") == ["current_affairs"]
    assert miss_limit_for("current_affairs_fan") == 6


def test_all_personas_have_both_fields():
    for persona, cfg in PERSONAS.items():
        assert "topics" in cfg and "miss_limit" in cfg
