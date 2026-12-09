"""Tests for static game-term correction."""
from pathlib import Path

import pytest
from term_dictionary import TermDictionary

DICTIONARY = TermDictionary.load(
    Path(__file__).parent.parent / "defaults" / "wow_forever_dictionary.json"
)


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
    ("is the barrens chat active", "is The Barrens chat active"),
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
