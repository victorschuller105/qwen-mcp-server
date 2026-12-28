import time

import pytest
import yaml

from voicectl.config import load_commands
from voicectl.nlu.normalize import apply_spoken_punctuation, clean_typed_text, is_hallucination
from voicectl.nlu.router import Router
from voicectl.speechtest import CORPUS, Judge


@pytest.fixture(scope="module")
def router():
    return Router(load_commands()["commands"])


@pytest.mark.parametrize("text,intent,slots", [
    ("Öffne Chrome.", "open_app", {"app": "Chrome"}),
    ("Öffner Chrome", "open_app", {"app": "Chrome"}),
    ("offne Chrome", "open_app", {"app": "Chrome"}),
    ("Öffne bitte mal Record Box.", "open_app", {"app": "Record Box"}),
    ("Mach ma Chrome auf", "open_app", {"app": "Chrome"}),
    ("Kannst du mal bitte Chrome öffnen?", "open_app", {"app": "Chrome"}),
    ("Starte den Taschenrechner", "open_app", {"app": "Taschenrechner"}),
    ("Schreibe: Hallo Welt, bitte melde dich!", "type_text", {"text": "Hallo Welt, bitte melde dich!"}),
    ("schreibe öffne Chrome", "type_text", {"text": "öffne Chrome"}),
    ("schreibe (test)", "type_text", {"text": "(test)"}),
    ("Rechne 3 mal 4", "calculate", {"expr": "3 mal 4"}),
    ("Rechne -5 + 3", "calculate", {"expr": "-5 + 3"}),
    ("Rechne38-9", "calculate", {"expr": "38-9"}),
    ("schließe das Fenster", "window", {"op": "close"}),
    ("Schliesse Chrome", "close_app", {"app": "Chrome"}),
    ("schließe Tab", "browser", {"op": "close_tab"}),
    ("Lautstärke 30%", "volume", {"op": "set", "num": 30}),
    ("Lautstärke auf dreißig Prozent", "volume", {"op": "set", "num": 30}),
    ("Mach die Musik bitte leiser", "volume", {"op": "down"}),
    ("Klick sieben", "click", {"num": 7}),
    ("Klick", "click", {}),
    ("Starte Diktat", "dictation", {"active": True}),
    ("Starte den PC neu.", "power", {"op": "restart"}),
    ("herunterfahren abbrechen", "abort_shutdown", {}),
    ("Merke: Rekobox heißt Rekordbox.", "learn_alias", {"alias": "Rekobox", "app": "Rekordbox"}),
    ("kaufe zehn Aktien", "forbidden", {"text": "zehn Aktien"}),
    ("Was ist die Hauptstadt von Frankreich?", None, None),
    ("Ich öffne gleich Chrome", None, None),
    ("", None, None), ("...", None, None), ("bitte mal", None, None),
])
def test_routing(router, text, intent, slots):
    match = router.route(text)
    if intent is None:
        assert match is None
    else:
        assert match.intent == intent
        assert {k: v for k, v in match.slots.items() if k != "only_if_expression"} == slots


@pytest.mark.parametrize("case", yaml.safe_load(CORPUS.read_text(encoding="utf-8")), ids=lambda c: c["say"])
def test_speech_corpus_as_text(case):
    """Perfekt erkannt muss jeder Satz des Sprachtests funktionieren, auch Dialekt."""
    assert Judge().problem(case["say"], case) is None


def test_every_pattern_reaches_its_own_intent(router):
    samples = {"app": "Spotify", "site": "YouTube", "text": "Hallo", "expr": "3 plus 4", "num": "5", "alias": "Dingsda"}
    for command in load_commands()["commands"]:
        for pattern in command["patterns"]:
            match = router.route(pattern.format(**samples))
            assert match and match.intent == command["intent"], pattern
            for key, value in (command.get("args") or {}).items():
                assert match.slots[key] == value, pattern


@pytest.mark.parametrize("text,expr", [
    ("38 minus 9.", "38 minus 9."), ("Watt is 30 minus 11", "30 minus 11"), ("Der Rechner, 120 plus 7.", "120 plus 7."),
    ("Wir haben 3 mal 4 Karten", None), ("Um 5 Uhr", None), ("Am 3. Mai", None),
])
def test_bare_expressions(router, text, expr):
    match = router.route(text)
    assert (match.slots["expr"] if match else None) == expr


def test_prompt_is_inert(router):
    """Gibt Whisper bei Lärm den eigenen Prompt zurück, darf nichts passieren."""
    from voicectl.asr import COMMAND_PROMPT

    words = COMMAND_PROMPT.replace(".", "").split(", ")
    assert router.route(COMMAND_PROMPT) is None
    for start in range(len(words)):
        for end in range(start + 2, len(words) + 1):
            match = router.route(", ".join(words[start:end]))
            # „schließe öffne“ und „öffne rechne“ suchen ein Programm, das es nicht gibt
            assert match is None or match.intent in ("calculate", "open_app", "close_app"), words[start:end]


@pytest.mark.parametrize("heard,intent", [
    ("Zroll nach unten.", "scroll"), ("Skoll nach unten.", "scroll"), ("Neue Tab.", "browser"),
    ("Hallo zusammen", None), ("Fahr den PC herrunder", None),
])
def test_similar_phrases(router, heard, intent):
    match = router.route(heard)
    assert (match.intent if match else None) == intent


def test_widget_examples_work(router):
    """Alles, was im Befehls-Widget steht, muss auch funktionieren."""
    from voicectl.cheatsheet import CHEATSHEET

    for _, _, examples in CHEATSHEET:
        for text in examples:
            steps = router.plan(text)
            assert steps and all(m.score == 100 for m in steps), text


@pytest.mark.parametrize("text,intents", [
    ("Öffne Chrome und suche nach Wetter Hamburg.", ["open_app", "web_search"]),
    ("Öffne Chrome, dann maximiere und dann scroll runter", ["open_app", "window", "scroll"]),
    ("Öffne Chrome und DartCounter", ["open_app", "open_app"]),
    ("Suche nach Romeo und Julia", ["web_search"]),
    ("Suche nach Wetter und zeige Nummern", ["web_search", "show_numbers"]),
    ("Schreibe Hallo und öffne Chrome", ["type_text"]),
    ("Rechne 3 mal 4 und öffne Chrome", ["calculate", "open_app"]),
    ("Rechne zwei und zwanzig plus drei", ["calculate"]),
    ("Und suche nach Wetter", ["web_search"]),
    ("Wir gehen zurück und dann essen wir", []),
    ("Mach die Musik leiser und fahr den PC herunter", ["volume", "power"]),
])
def test_several_commands(router, text, intents):
    steps = router.plan(text, lambda name: name.lower() in ("chrome", "dartcounter"))
    assert [m.intent for m in steps] == intents


def test_joined_free_text_stays_whole(router):
    assert router.plan("Suche nach Romeo und Julia")[0].slots["text"] == "Romeo und Julia"
    assert router.plan("Schreibe Hallo und öffne Chrome")[0].slots["text"] == "Hallo und öffne Chrome"


def test_corrections_only_touch_numbers():
    router = Router(load_commands()["commands"], {"dreizen": "13"})
    assert router.route("klick dreizen").slots["num"] == 13
    assert router.route("rechne dreizen plus 1").slots["expr"] == "13 plus 1"
    assert router.route("schreibe dreizen").slots["text"] == "dreizen"


def test_fast_enough(router):
    start = time.perf_counter()
    for _ in range(50):
        router.route("schreibe das ist ein etwas längerer Satz mit vielen Wörtern darin")
    assert (time.perf_counter() - start) / 50 < 0.02


def test_hallucinations():
    for text in ("Untertitel der Amara.org-Community", "Vielen Dank.", "Vielen Dank fürs Zuschauen!", " . ",
                 "ja ja ja ja ja ja ja ja"):
        assert is_hallucination(text), text
    assert not is_hallucination("Schreibe vielen Dank")


@pytest.mark.parametrize("spoken,written", [
    ("Hallo Komma wie geht es dir Fragezeichen", "Hallo, wie geht es dir?"),
    ("Hallo, Komma, Test. Neue Zeile. zwei", "Hallo, Test\nZwei"),
    ("Preis Doppelpunkt 5 Euro Punkt", "Preis: 5 Euro."),
    ("Das ist gut Punkt das auch", "Das ist gut. Das auch"),
    ("Pünktlich um acht", "Pünktlich um acht"),
])
def test_spoken_punctuation(spoken, written):
    assert apply_spoken_punctuation(spoken) == written


def test_clean_typed_text():
    assert clean_typed_text("Hallo.") == "Hallo"
    assert clean_typed_text("Das ist ein ganzer Satz.") == "Das ist ein ganzer Satz."
    assert clean_typed_text("a\x1bb\nc") == "abc"
