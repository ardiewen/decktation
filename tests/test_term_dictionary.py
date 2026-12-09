"""Tests for static game-term correction."""
import json
from pathlib import Path

import pytest
from term_dictionary import TermDictionary

DICTIONARY_PATH = Path(__file__).parent.parent / "defaults" / "wow_forever_dictionary.json"
DICTIONARY = TermDictionary.load(DICTIONARY_PATH)


@pytest.mark.parametrize("heard, expected", [
    ("meet me in elwin forest", "meet me in Elwynn Forest"),
    ("allwin forest has wolves", "Elwynn Forest has wolves"),
    ("elwynn forest", "Elwynn Forest"),
    ("anyone in elwin forest?", "anyone in Elwynn Forest?"),
    ("going to storm wind", "going to Stormwind"),
    ("see you in iron forge", "see you in Ironforge"),
    ("darn assus is far", "Darnassus is far"),
    ("orgrimar portal please", "Orgrimmar portal please"),
    ("cast frost bolt on him", "cast Frostbolt on him"),
    ("is the barrens chat active", "is the Barrens chat active"),
    ("heading to river glades", "heading to Riverglades"),
    ("meet at rog mar", "meet at Rog'mar"),
    ("lfg crawl dock stronghold", "LFG Krol'dok Stronghold"),
    ("42 prot warrior effigy uldaman", "42 prot warrior LFG Uldaman"),
])
def test_corrects_game_terms(heard, expected):
    assert DICTIONARY.correct(heard) == expected


def test_lowercase_casing_applies_to_every_term():
    assert DICTIONARY.correct("allwin forest lfg", "lower") == "elwynn forest lfg"


def test_off_leaves_text_unchanged():
    assert DICTIONARY.correct("allwin forest lfg", "off") == "allwin forest lfg"


def test_short_forms_are_never_expanded():
    assert DICTIONARY.correct("meet in org") == "meet in Org"
    assert DICTIONARY.correct("lf tank for brd") == "lf tank for BRD"


def test_contextual_mishearing_needs_another_game_term():
    assert DICTIONARY.correct("what an effigy") == "what an effigy"


@pytest.mark.parametrize("chat", [
    "the forest is nice tonight",
    "i will be right back",
    "well that went fine",
    "if you need help just ask",
    "can someone guide me there",
    "thanks for the group everyone",
    "where do I turn in this quest",
    "anyone want to run it again",
    "my bags are full brb",
    "heading out for dinner",
    "that boss hits really hard",
    "good luck have fun",
    "port me please",
    "fire in the hole",
    "who is tanking",
    "I'm going to bed soon",
    "does anyone know the way",
    "sell me some water",
    "the river is over there",
    "we need a healer",
])
def test_plain_chat_is_unchanged(chat):
    assert DICTIONARY.correct(chat) == chat


@pytest.mark.parametrize("heard, expected", [
    ("orgrimmar's bank is busy", "Orgrimmar's bank is busy"),
    ("meet at stormwind's gate", "meet at Stormwind's gate"),
    ("iron forges", "iron forges"),  # a fuzzy match never drops a plural s
    ("'elwin forest'", "'Elwynn Forest'"),
    ('"elwin forest" is nice', '"Elwynn Forest" is nice'),
])
def test_suffixes_and_quotes_are_kept(heard, expected):
    assert DICTIONARY.correct(heard) == expected


@pytest.mark.parametrize("heard, expected", [
    ("the mc burned an effigy", "the MC burned an effigy"),
    ("what an effigy in org", "what an effigy in Org"),
    ("the effigy, with lfg", "the effigy, with LFG"),
    ("an effigy in sw", "an effigy in SW"),
])
def test_contextual_mishearing_needs_two_other_game_terms(heard, expected):
    assert DICTIONARY.correct(heard) == expected


@pytest.mark.parametrize("text", ["hello  there\nnext", "   ", "", "line one\n"])
def test_unchanged_text_is_returned_exactly(text):
    assert DICTIONARY.correct(text) == text


def test_only_matched_spans_are_replaced():
    assert DICTIONARY.correct("go  to\telwin forest\n now") == "go  to\tElwynn Forest\n now"


def test_lowercase_protected_word_keeps_capitalized_token():
    assert DICTIONARY.correct("Prot warrior lfg") == "Prot warrior LFG"


def test_multi_word_term_can_start_with_a_protected_word():
    dictionary = TermDictionary({"terms": ["Ret Aura"], "protected": ["ret"]})
    assert dictionary.correct("ret aura on") == "Ret Aura on"
    assert dictionary.correct("ret pally") == "ret pally"
    dictionary = TermDictionary({"terms": ["Ret Aura"],
                                 "mishearings": [{"heard": "ret", "term": "Retribution"}]})
    assert dictionary.correct("ret aura on") == "Ret Aura on"
    assert dictionary.correct("ret pally") == "Retribution pally"


def test_unknown_casing_is_rejected():
    with pytest.raises(ValueError):
        DICTIONARY.correct("elwin forest", "Game")


def test_large_dictionary_stays_fast():
    # Perf check: 5,000 synthetic terms must not make a 20-word message slow.
    import random
    import time
    rng = random.Random(1)
    syllables = "ka ro mi el wyn dor thal gar an is ur ost bel fen mor ash rin vel tor zul".split()

    def word():
        return "".join(rng.choice(syllables) for _ in range(rng.randint(2, 4))).capitalize()

    terms = [" ".join(word() for _ in range(rng.choice([1, 1, 2, 2, 3]))) for _ in range(5000)]
    dictionary = TermDictionary({"terms": terms + ["Elwynn Forest", "Stormwind"], "protected": ["LFG"]})
    messages = [
        "meet me in elwin forest after we finish the quest and then we can go to stormwind together okay",
        "anyone around ashen valley want to group up for the elite quest near the old tower east of the lake",
    ]
    for message in messages:
        timings = []
        for _ in range(3):  # Best of three ignores scheduler noise on shared CI runners.
            started = time.perf_counter()
            dictionary.correct(message)
            timings.append(time.perf_counter() - started)
        assert min(timings) < 0.02


def test_starts_with_term_needs_the_game_spelling_first():
    assert DICTIONARY.starts_with_term("Elwynn Forest has wolves")
    assert DICTIONARY.starts_with_term("LFG Uldaman")
    assert not DICTIONARY.starts_with_term("elwynn forest has wolves")
    assert not DICTIONARY.starts_with_term("wolves in Elwynn Forest")
    assert not DICTIONARY.starts_with_term("")


def test_first_word_channels_are_loaded():
    assert DICTIONARY.first_word_channels == {"guide": "guild"}


@pytest.mark.parametrize("heard, expected", [
    ("barrens chat", "Barrens chat"),
    ("in the barrens", "in the Barrens"),
    ("The barrens is huge", "The Barrens is huge"),
])
def test_leading_the_of_a_term_is_optional_and_keeps_speaker_casing(heard, expected):
    assert DICTIONARY.correct(heard) == expected


def test_leading_the_term_in_lowercase_mode():
    assert DICTIONARY.correct("in the barrens", "lower") == "in the barrens"


def test_longer_span_wins_a_tie():
    assert DICTIONARY.correct("storm wind city is pretty") == "Stormwind City is pretty"
    assert DICTIONARY.correct("stormwind guards") == "Stormwind guards"


def test_fire_bolt_is_firebolt():
    assert DICTIONARY.correct("fire bolt him") == "Firebolt him"
    assert DICTIONARY.correct("cast fire ball") == "cast Fireball"


@pytest.mark.parametrize("text", ["Orgrimmar's bank is busy", "Goldshire's inn",
                                  "Elwynn Forest's wolves are mean", "The Barrens is huge"])
def test_starts_with_term_accepts_possessives_and_the(text):
    assert DICTIONARY.starts_with_term(text)


def test_starts_with_term_rejects_a_plain_the():
    assert not DICTIONARY.starts_with_term("The forest is quiet")
    assert not DICTIONARY.starts_with_term("the Barrens")


@pytest.mark.parametrize("heard, expected", [
    ("meet at storm winds gate", "meet at storm winds gate"),  # plural rule keeps "winds"
    ("the storm winds gate is shut", "the storm winds gate is shut"),
    ("meet at storm wind gate", "meet at Stormwind gate"),
])
def test_fuzzy_match_never_replaces_a_spoken_word(heard, expected):
    assert DICTIONARY.correct(heard) == expected


_COMMON_WORDS = ["gate", "is", "has", "today", "guards", "bank", "inn", "people", "quest", "group"]


@pytest.mark.parametrize("term", [term for term in json.loads(DICTIONARY_PATH.read_text())["terms"]
                                  if len(term.split()) > 1])
def test_leading_words_plus_common_word_do_not_become_the_full_term(term):
    leading = " ".join(term.split()[:-1]).lower()
    for word in _COMMON_WORDS:
        assert term not in DICTIONARY.correct(f"{leading} {word}")


def test_mishearing_term_with_leading_the_keeps_one_article():
    dictionary = TermDictionary({"terms": ["The Barrens"],
                                 "mishearings": [{"heard": "bear ends", "term": "The Barrens"}]})
    assert dictionary.correct("in the bear ends") == "in the Barrens"
    assert dictionary.correct("bear ends chat") == "Barrens chat"
