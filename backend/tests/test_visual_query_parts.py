from services.chat.query import _visual_query_parts, _visual_query_variants


def test_two_things_joined_by_and_become_two_parts():
    assert _visual_query_parts("is there a horse and a cart?") == ["horse", "cart"]


def test_a_person_word_before_with_keeps_its_description_together():
    assert _visual_query_parts("do we see a man with a blue helmet and also a bicycle in the frame?") == [
        "man with blue helmet",
        "bicycle",
    ]


def test_with_between_two_things_splits_them():
    assert _visual_query_parts("green boots with the suitcase") == ["green boots", "suitcase"]


def test_adjectives_stay_with_their_noun():
    parts = _visual_query_parts("people in yellow coats and a dog")
    assert parts == ["people yellow coats", "dog"]
    assert "yellow" not in parts and "coats" not in parts


def test_a_single_compound_noun_adds_its_head_noun():
    assert _visual_query_parts("show me the fire truck") == ["fire truck", "truck"]


def test_a_single_thing_returns_no_parts():
    assert _visual_query_parts("show me the bridge") == []
    assert _visual_query_parts("person swimming") == []  # an action, not a compound noun
    assert _visual_query_parts("") == []


def test_dangling_prepositions_are_trimmed_and_parts_are_capped():
    assert _visual_query_parts("a cat as well as a lamp") == ["cat", "lamp"]
    assert _visual_query_parts("a dog and a cat and a horse and a cow") == ["dog", "cat", "horse"]


def test_variants_are_unchanged_by_the_shared_helpers():
    assert _visual_query_variants("is person swimming in this film?") == [
        "person swimming",
        "is person swimming in this film?",
    ]
