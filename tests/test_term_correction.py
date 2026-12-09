"""Game-term dictionary correction in the voice service (WoW Forever profile)."""
import json
from pathlib import Path

import pytest
from wow_voice_chat import WoWVoiceChat

PRESETS = json.loads((Path(__file__).parent.parent / "defaults" / "game_presets.json").read_text())


class FakeWorker:
    def __init__(self, text):
        self.text = text
        self.process = type("Process", (), {"pid": 123})()

    def transcribe(self, audio, language, prompt):
        return self.text


class FakeAudio(list):
    dtype = "float32"


def service(text, game="wow_forever", casing=None, **kwargs):
    preset = dict(PRESETS[game])
    if casing:
        preset["term_casing"] = casing
    voice = WoWVoiceChat(lazy_load=True, preset=preset, **kwargs)
    voice.whisper_worker = FakeWorker(text)
    voice.inference_device = "cpu"
    voice.save_audio_to_wav = lambda *args, **kwargs: None
    voice._prepare_audio = lambda audio, sample_rate: FakeAudio([0.0, 0.1])
    voice._load_model = lambda: True
    return voice


def dictate(voice):
    return voice._parse_channel_and_text(voice.transcribe_audio([0.0, 0.1]))


@pytest.mark.parametrize("casing, expected", [
    ("game", "meet me in Elwynn Forest"),
    ("lower", "meet me in elwynn forest"),
    ("off", "meet me in elwin forest"),
])
def test_forever_profile_corrects_terms_per_casing(casing, expected):
    voice = service("meet me in elwin forest", casing=casing)
    assert dictate(voice) == ("say", expected, False)
    assert voice.last_uncorrected_transcription == "meet me in elwin forest"


def test_forever_preset_defaults_to_game_casing():
    voice = service("meet me in elwin forest")
    assert voice.term_casing == "game"
    assert dictate(voice)[1] == "meet me in Elwynn Forest"


def test_guide_as_first_word_selects_guild():
    assert dictate(service("guide, anyone around?")) == ("guild", "anyone around?", True)
    assert dictate(service("Guide: anyone around")) == ("guild", "anyone around", True)


def test_guide_elsewhere_is_untouched():
    assert dictate(service("the guide says go left")) == ("say", "the guide says go left", False)


def test_guide_without_guild_channel_uses_default():
    voice = service("guide, anyone around?")
    voice.set_preset({**voice.preset, "channels": {"say": "/s ", "type": ""}})
    assert dictate(voice) == ("say", "guide, anyone around?", False)


def test_guide_routing_is_off_with_casing_off():
    assert dictate(service("guide, anyone around?", casing="off")) == (
        "say", "guide, anyone around?", False)


def test_casual_formatting_keeps_leading_term_capitalized():
    assert dictate(service("allwin forest has wolves")) == ("say", "Elwynn Forest has wolves", False)
    assert dictate(service("Party, allwin forest has wolves")) == (
        "party", "Elwynn Forest has wolves", True)
    assert dictate(service("allwin forest has wolves", casing="lower")) == (
        "say", "elwynn forest has wolves", False)
    assert dictate(service("Wolves in allwin forest")) == ("say", "wolves in Elwynn Forest", False)


def test_slash_commands_are_not_corrected():
    assert dictate(service("command dance elwin")) == ("command", "/dance elwin", False)


@pytest.mark.parametrize("heard, expected", [
    ("party, elwin forest", ("party", "Elwynn Forest", True)),
    ("guild storm wind", ("guild", "Stormwind", True)),
    ("raid: lfg uldaman", ("raid", "LFG Uldaman", True)),
])
def test_channel_triggers_still_route(heard, expected):
    assert dictate(service(heard)) == expected


@pytest.mark.parametrize("language", ["de", "fr"])
def test_explicit_non_english_is_not_corrected(language):
    voice = service("guide, elwin forest", transcription_language=language)
    assert voice.transcribe_audio([0.0, 0.1]) == "guide, elwin forest"
    assert voice._parse_channel_and_text("guide, elwin forest")[0] == "say"


@pytest.mark.parametrize("kwargs", [{}, {"transcription_language": "en"},
                                    {"transcription_language": "auto"},
                                    {"transcription_language": "de", "model_size": "parakeet-v3"}])
def test_english_and_auto_detect_are_corrected(kwargs):
    assert service("meet me in elwin forest", **kwargs).transcribe_audio([0.0, 0.1]) == (
        "meet me in Elwynn Forest")


@pytest.mark.parametrize("game, expected", [
    ("wow", ("say", "guide, meet me in elwin forest", False)),
    ("guildwars2", ("say", "guide, meet me in elwin forest", False)),
    ("generic", ("type", "guide, meet me in elwin forest", False)),
])
def test_profiles_without_dictionary_are_unaffected(game, expected):
    voice = service("guide, meet me in elwin forest", game=game)
    assert voice.term_dictionary is None
    assert voice.transcribe_audio([0.0, 0.1]) == "guide, meet me in elwin forest"
    assert dictate(voice) == expected
    assert dictate(service("Allwin forest has wolves.", game=game))[1] == (
        "Allwin forest has wolves." if game == "generic" else "allwin forest has wolves")


def test_switching_preset_loads_and_drops_dictionary():
    voice = service("meet me in elwin forest", game="wow")
    voice.set_preset(PRESETS["wow_forever"])
    assert voice.transcribe_audio([0.0, 0.1]) == "meet me in Elwynn Forest"
    voice.set_preset(PRESETS["wow"])
    assert voice.term_dictionary is None
    assert voice.transcribe_audio([0.0, 0.1]) == "meet me in elwin forest"


def test_missing_dictionary_file_leaves_correction_off():
    voice = service("meet me in elwin forest")
    voice.set_preset({**PRESETS["wow_forever"], "dictionary": "../missing.json"})
    assert voice.term_dictionary is None
    assert voice.transcribe_audio([0.0, 0.1]) == "meet me in elwin forest"


def test_invalid_stored_casing_falls_back_to_game():
    voice = service("meet me in elwin forest", casing="Loud")
    assert voice.term_casing == "game"
    assert dictate(voice)[1] == "meet me in Elwynn Forest"


def test_dictionary_module_and_data_are_installed():
    root = Path(__file__).parents[1]
    assert "src/term_dictionary.py" in (root / "backend/entrypoint.sh").read_text()
    for script in ("install_to_decky.sh", "update_decktation_plugin.sh"):
        assert 'cp "$SOURCE_DIR/backend/src/term_dictionary.py" "$PLUGIN_DIR/bin/"' in (
            root / script).read_text()
    assert 'cp "$SOURCE_DIR/defaults/wow_forever_dictionary.json" "$PLUGIN_DIR/"' in (
        root / "install_to_decky.sh").read_text()


@pytest.mark.parametrize("heard", ["Guide me to Ironforge", "Guide says go left",
                                   "guide anyone around", "Guide."])
def test_guide_routes_only_with_comma_or_colon(heard):
    channel, message, spoken = dictate(service(heard))
    assert (channel, spoken) == ("say", False)
    assert message.lower().startswith("guide")


def test_real_triggers_keep_space_separator():
    assert dictate(service("guild anyone around"))[0] == "guild"


@pytest.mark.parametrize("heard, expected", [
    ("Orgrimmar's bank is busy", "Orgrimmar's bank is busy"),
    ("orgrimmar's bank is busy", "Orgrimmar's bank is busy"),
    ("goldshire's inn", "Goldshire's inn"),
    ("Elwin forest's wolves are mean", "Elwynn Forest's wolves are mean"),
    ("The barrens is huge", "The Barrens is huge"),
])
def test_casual_formatting_keeps_leading_possessive_term(heard, expected):
    assert dictate(service(heard))[1] == expected


def test_preset_switch_between_check_and_use_keeps_one_snapshot():
    # The switch lands after the service decided to correct, before the dictionary is used.
    voice = service("party, allwin forest has wolves")
    channel_prefix = voice._channel_prefix

    def switching_prefix(*args):
        voice.set_preset(PRESETS["wow"])
        return channel_prefix(*args)
    voice._channel_prefix = switching_prefix
    text = voice.transcribe_audio([0.0, 0.1])
    assert text == "party, Elwynn Forest has wolves"
    voice.set_preset(PRESETS["wow_forever"])
    assert voice._parse_channel_and_text(text) == ("party", "Elwynn Forest has wolves", True)


def test_preset_switch_swaps_casual_case_with_the_dictionary():
    # casual_case belongs to the same snapshot, so a parse never mixes two profiles.
    voice = service("Elwin forest has wolves")
    voice.set_preset(PRESETS["generic"])
    assert (voice.term_dictionary, voice.casual_case) == (None, False)
    voice.set_preset(PRESETS["wow_forever"])
    assert voice.casual_case is True and voice.term_dictionary is not None
    with pytest.raises(AttributeError):
        voice.casual_case = False  # Only set_preset changes it, together with the dictionary.
