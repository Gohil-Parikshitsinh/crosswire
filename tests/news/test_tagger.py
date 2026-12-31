from engine.news import tagger


def tag(id_):
    return {"id": id_, "type": "keyword", "webTitle": id_}


def test_sport_section_no_tags_is_other_sport():
    topic, subtopic, tag_source = tagger.classify("sport", [])
    assert topic == "sports"
    assert subtopic == "other_sport"
    assert tag_source == "section"


def test_sport_section_with_cricket_tag():
    topic, subtopic, _ = tagger.classify("sport", [tag("sport/cricket")])
    assert topic == "sports"
    assert subtopic == "cricket"


def test_football_section_is_sports_football():
    topic, subtopic, _ = tagger.classify("football", [])
    assert topic == "sports"
    assert subtopic == "football"


def test_any_sport_tag_forces_sports_even_off_section():
    # An article filed outside sport/football but tagged sport/* is still sports.
    topic, subtopic, _ = tagger.classify("australia-news", [tag("sport/rugby-union")])
    assert topic == "sports"
    assert subtopic == "rugby"


def test_tennis_and_f1_subtopics():
    topic, subtopic, _ = tagger.classify("sport", [tag("sport/tennis")])
    assert (topic, subtopic) == ("sports", "tennis")

    topic, subtopic, _ = tagger.classify("sport", [tag("sport/formulaone")])
    assert (topic, subtopic) == ("sports", "f1")


def test_entertainment_sections():
    assert tagger.classify("film", [])[:2] == ("entertainment", "film")
    assert tagger.classify("music", [])[:2] == ("entertainment", "music")
    assert tagger.classify("tv-and-radio", [])[:2] == ("entertainment", "tv")
    assert tagger.classify("culture", [])[:2] == ("entertainment", "other_ent")
    assert tagger.classify("stage", [])[:2] == ("entertainment", "other_ent")
    assert tagger.classify("games", [])[:2] == ("entertainment", "other_ent")
    assert tagger.classify("artanddesign", [])[:2] == ("entertainment", "other_ent")


def test_entertainment_celebrity_tag_overrides_section():
    topic, subtopic, _ = tagger.classify("culture", [tag("culture/celebrity")])
    assert topic == "entertainment"
    assert subtopic == "celebrity"


def test_current_affairs_sections():
    assert tagger.classify("politics", [])[:2] == ("current_affairs", "politics")
    assert tagger.classify("business", [])[:2] == ("current_affairs", "business")
    assert tagger.classify("money", [])[:2] == ("current_affairs", "business")
    assert tagger.classify("technology", [])[:2] == ("current_affairs", "tech")
    for sec in ("world", "uk-news", "us-news", "australia-news", "global-development"):
        assert tagger.classify(sec, [])[:2] == ("current_affairs", "world")
    assert tagger.classify("law", [])[:2] == ("current_affairs", "other_ca")
    assert tagger.classify("environment", [])[:2] == ("current_affairs", "other_ca")
    assert tagger.classify("media", [])[:2] == ("current_affairs", "other_ca")


def test_other_sections():
    for sec in (
        "science",
        "lifeandstyle",
        "food",
        "travel",
        "fashion",
        "books",
        "education",
        "society",
    ):
        topic, subtopic, _ = tagger.classify(sec, [])
        assert topic == "other"
        assert subtopic == sec


def test_unknown_section_falls_back_to_other_and_logs_once(caplog):
    tagger.reset_unknown_section_log()
    with caplog.at_level("WARNING"):
        topic1, _, _ = tagger.classify("some-new-section", [])
        topic2, _, _ = tagger.classify("some-new-section", [])
    assert topic1 == "other"
    assert topic2 == "other"
    warnings = [r for r in caplog.records if "some-new-section" in r.message]
    assert len(warnings) == 1
