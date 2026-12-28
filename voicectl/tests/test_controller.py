import pytest
from conftest import CHROME, NOTEPAD, REKORDBOX, TRADING

from voicectl.config import load_commands
from voicectl.desktop.uia_types import Element
from voicectl.nlu import llm_fallback
from voicectl.policy.guard import Guard, Verdict, Window


def test_calculate_shows_and_copies(ctl):
    ctl.handle("Rechne achtunddreißig minus neun")
    assert ctl.ui.last == ("ok", "38 − 9 = 29")
    assert ctl.desktop.clipboard == "29"


def test_open_running_app_is_focused(ctl):
    ctl.handle("öffne Chrome")
    assert ctl.desktop.log == [("activate", 2)]


def test_open_closed_app_is_started(ctl):
    ctl.handle("öffne Record Box")
    assert ctl.desktop.log == [("open", r"shell:AppsFolder\{6D809377}\rekordbox\rekordbox.exe")]


def test_type_text(ctl):
    ctl.handle("Schreibe Grüße, Straße, 5 €")
    assert ctl.desktop.log == [("type", "Grüße, Straße, 5 €")]


def test_long_text_is_pasted(ctl):
    ctl.handle("schreibe " + "das ist ein langer Text " * 12)
    assert ctl.desktop.log[0][0] == "paste"


def test_no_typing_after_focus_change(ctl):
    ctl.desktop.front = CHROME
    ctl.handle("schreibe geheim", window=NOTEPAD)
    assert ctl.desktop.log == [] and ctl.ui.last[0] == "error"


@pytest.mark.parametrize("text,ignored", [
    ("öffne Chrome", False), ("lauter", False), ("38 minus 9", False), ("Fenster links", False),
    ("Wir haben gestern über die Musik gesprochen.", True), ("Ich glaube, morgen wird das Wetter besser.", True),
    ("Fensta linkz", True), ("Das Fenster ist links kaputt", True), ("Kannst du mir das Salz geben", True),
])
def test_handsfree_does_not_guess(ctl, text, ignored):
    assert ctl.ignores(text) is ignored


def test_handsfree_answers_and_dictation_are_heard(ctl):
    ctl.handle("sende")
    assert not ctl.ignores("bestätigen") and not ctl.ignores("irgendwas")  # bricht die Frage ab
    ctl.cancel()
    ctl.dictation = True
    assert not ctl.ignores("Wir haben gestern gesprochen")


def test_tab_switch_to_trading_site_is_noticed(ctl):
    """Gleiches Fenster, neuer Titel: Der Nutzer hat beim Sprechen den Tab gewechselt."""
    ctl.desktop.front = Window(2, "BTC – TradingView - Google Chrome", "chrome.exe")
    for text in ("schreibe 100", "neuer Tab", "scroll runter"):
        ctl.handle(text, window=CHROME)
    assert ctl.desktop.log == []
    ctl.desktop.front = CHROME
    ctl.handle("sende")
    ctl.desktop.front = Window(2, "BTC – TradingView - Google Chrome", "chrome.exe")
    ctl.confirm()
    assert ctl.desktop.log == []


CRITICAL = ["fahr den PC herunter", "neu starten", "abmelden", "lösche das", "sende die Nachricht"]


@pytest.mark.parametrize("text", CRITICAL)
def test_critical_needs_confirmation(ctl, text):
    ctl.handle(text)
    assert ctl.desktop.log == [] and ctl.ui.last[0] == "confirm"
    ctl.handle("bestätigen")
    assert len(ctl.desktop.log) == 1


@pytest.mark.parametrize("text", CRITICAL)
@pytest.mark.parametrize("reply", ["nein", "abbrechen", "öffne Chrome", "blabla", "", "Vielen Dank."])
def test_critical_cancelled_by_anything_else(ctl, text, reply):
    ctl.handle(text)
    ctl.handle(reply)
    ctl.handle("bestätigen")
    ctl.confirm()
    assert not [x for x in ctl.desktop.log if x[0] in ("shutdown", "press")]


def test_confirmation_times_out(ctl):
    ctl.handle("fahr den PC herunter")
    ctl.clock.now += 5.1
    ctl.handle("bestätigen")
    ctl.confirm()
    assert ctl.desktop.log == []


def test_deadline_waits_for_spoken_answer(ctl):
    ctl.handle("fahr den PC herunter")
    ctl.clock.now += 4
    ctl.hold_confirmation()  # Taste gedrückt, Nutzer spricht
    ctl.clock.now += 3
    ctl.handle("bestätigen")
    assert ctl.desktop.log[0][0] == "shutdown"


def test_confirmed_delete_checks_window_again(ctl):
    ctl.handle("lösche das")
    ctl.desktop.front = CHROME
    ctl.confirm()
    assert ctl.desktop.log == []


def test_config_cannot_lower_risk(settings, ctl):
    assert ctl.guard.check("power", 0, NOTEPAD).verdict is Verdict.CONFIRM
    assert ctl.guard.check("forbidden", 0, NOTEPAD).verdict is Verdict.BLOCK


@pytest.mark.parametrize("window", [TRADING, Window(9, "BTC – TradingView - Google Chrome", "chrome.exe")])
@pytest.mark.parametrize("text", ["schreibe 100", "sende", "lösche", "klick 1", "neuer tab", "scroll runter"])
def test_trading_windows_get_no_input(ctl, window, text):
    ctl.desktop.front = window
    ctl.handle(text)
    ctl.confirm()
    assert ctl.desktop.log == []


def test_buying_is_never_possible(ctl):
    ctl.handle("kaufe zehn Aktien")
    ctl.confirm()
    assert ctl.desktop.log == [] and "von Hand" in ctl.ui.toasts[0][1]


def test_dj_mode_only_allows_whitelist(ctl):
    ctl.desktop.front = REKORDBOX
    for command in load_commands()["commands"]:
        if command["intent"] in ctl.settings["policy"]["dj_mode_intents"]:
            continue
        for pattern in command["patterns"]:
            ctl.handle(pattern.format(app="Spotify", text="Hallo", expr="3 plus 4", num="5", alias="Dingsda"))
            ctl.confirm()
    assert ctl.desktop.log == []
    ctl.handle("rechne 3 plus 4")
    assert ctl.desktop.clipboard == "7"


def test_closing_dj_app_needs_confirmation(ctl):
    ctl.desktop.open_windows.append(REKORDBOX)
    ctl.handle("schließe Rekordbox")
    assert ctl.desktop.log == []
    ctl.handle("bestätigen")
    assert ctl.desktop.log == [("window_op", 3, "close")]


def test_admin_window_is_reported(ctl):
    ctl.desktop.front = Window(7, "Setup", "setup.exe", elevated=True)
    ctl.handle("schreibe hallo")
    assert ctl.desktop.log == [] and "Administrator" in ctl.ui.last[1]


def test_dictation(ctl):
    ctl.handle("Diktat starten")
    ctl.handle("Hallo Komma öffne Chrome")
    ctl.handle("Diktat beendet.")
    ctl.handle("lauter")
    assert ctl.desktop.log[0] == ("type", "Hallo, öffne Chrome ")
    assert ctl.desktop.volume == 60


def test_volume_limits(ctl):
    ctl.desktop.volume = 95
    ctl.handle("lauter")
    assert ctl.desktop.volume == 100
    ctl.handle("Lautstärke 300")
    assert ctl.desktop.volume == 100 and ctl.ui.last[0] == "error"


def test_browser_only_in_browser(ctl):
    ctl.handle("schließe Tab")
    assert ctl.desktop.log == []
    ctl.desktop.front = CHROME
    ctl.handle("schließe Tab")
    assert ctl.desktop.log == [("press", "ctrl", "w")]


def test_search_is_encoded(ctl):
    ctl.handle("Suche nach Käse & Brot.")
    assert ctl.desktop.log == [("open", "https://www.google.com/search?q=K%C3%A4se+%26+Brot")]


def test_learn_alias(ctl):
    ctl.handle("Merke: Krachkiste heißt Rekordbox")
    ctl.handle("öffne Krachkiste")
    assert ctl.desktop.log[0][0] == "open"
    assert load_commands()["learned"] == {"krachkiste": "rekordbox"}


# Klicken ------------------------------------------------------------------------


class FakeUia:
    def __init__(self, names):
        self.elements = [Element(n, (i * 100, 0, i * 100 + 50, 20)) for i, n in enumerate(names)]
        self.invoked, self.there, self.label = [], True, ""

    def clickable_elements(self, handle, rect):
        return self.elements

    def is_still_there(self, element):
        return self.there

    def invoke(self, element):
        self.invoked.append(element.name)
        return True

    def name_at(self, x, y):
        return self.label


def test_click_by_number(ctl):
    ctl.overlay._uia = FakeUia(["Datei", "Bearbeiten"])
    ctl.handle("zeige Nummern")
    ctl.handle("klick drei")
    assert "1 bis 2" in ctl.ui.last[1]
    ctl.handle("klick zwei")
    assert ctl.overlay.uia.invoked == ["Bearbeiten"]
    ctl.handle("klick zwei")
    assert ctl.overlay.uia.invoked == ["Bearbeiten"]


def test_click_refuses_buying_and_confirms_sending(ctl):
    ctl.overlay._uia = FakeUia(["Jetzt kaufen", "Senden"])
    ctl.handle("zeige Nummern")
    ctl.handle("klick eins")
    ctl.confirm()
    assert ctl.overlay.uia.invoked == []
    ctl.handle("klick zwei")
    assert ctl.overlay.uia.invoked == [] and ctl.ui.last[0] == "confirm"
    ctl.handle("bestätigen")
    assert ctl.overlay.uia.invoked == ["Senden"]


def test_stale_numbers_are_refused(ctl):
    ctl.overlay._uia = FakeUia(["A"])
    ctl.handle("zeige Nummern")
    ctl.overlay.uia.there = False
    ctl.handle("klick eins")
    ctl.overlay.uia.there = True
    ctl.handle("zeige Nummern")
    ctl.clock.now += 31
    ctl.handle("klick eins")
    ctl.handle("zeige Nummern")
    ctl.desktop.front = CHROME
    ctl.handle("klick eins")
    assert ctl.overlay.uia.invoked == []


def test_grid_fallback_and_refinement(ctl):
    ctl.overlay._uia = FakeUia([])
    ctl.handle("zeige Nummern")
    ctl.handle("Feld fünf")
    assert ctl.overlay.region == (300, 200, 600, 400)
    ctl.handle("klick neun")
    assert ctl.desktop.log == [("click", 550, 366, 1)]


def test_grid_click_reads_label(ctl):
    ctl.overlay._uia = FakeUia([])
    ctl.overlay.uia.label = "Zahlungspflichtig bestellen"
    ctl.handle("zeige Raster")
    ctl.handle("klick fünf")
    assert ctl.desktop.log == []


@pytest.mark.parametrize("name,verdict", [
    ("Kaufen", "block"), ("Verkaufen", "block"), ("Place Order", "block"), ("Order", "block"),
    ("Löschen", "confirm"), ("Absenden", "confirm"), ("Datei", "allow"), ("Ordner", "allow"),
    ("Einkaufsliste", "allow"), ("Sortieren", "allow"),
])
def test_click_target_names(name, verdict):
    assert Guard.check_click_target(name).verdict.value == verdict


# LLM ----------------------------------------------------------------------------


def call(name, **arguments):
    return {"function": {"name": name, "arguments": arguments}}


@pytest.mark.parametrize("calls", [
    [call("power", op="shutdown")], [call("type_text", text="x")], [call("volume", op="explode")],
    [call("open_app", app="x", extra="y")], [call("open_app")], [call("open_app", app=5)], "quatsch", [None],
    [call("volume", op="up")] * 9, [call("open_app", app="Chrome"), call("shell", cmd="del")],
])
def test_llm_only_whitelisted_tools(calls):
    assert llm_fallback.validate(calls) == []


def test_llm_plan_runs_through_guard(ctl, monkeypatch):
    ctl.settings["llm"]["enabled"] = True
    plan = [call("volume", op="down"), call("open_app", app="Chrome")]
    monkeypatch.setattr(llm_fallback, "ask", lambda *a: llm_fallback.validate(plan))
    ctl.handle("mach mal die Musik leiser und öffne danach Chrome")
    assert ctl.desktop.volume == 40 and ctl.desktop.log[-1] == ("activate", 2)
    ctl.desktop.front = REKORDBOX
    ctl.handle("mach mal die Musik leiser und öffne danach Chrome")
    assert ctl.desktop.volume == 40


def test_llm_offline_is_not_fatal(ctl):
    ctl.settings["llm"].update(enabled=True, url="http://127.0.0.1:9", timeout_s=1)
    ctl.handle("mach irgendwas Schönes")
    assert "Nicht verstanden" in ctl.ui.last[1]
