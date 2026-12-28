"""Ein Handler je Intent. Rückgabe = Meldung fürs Overlay, Fehler als ActionError."""

from __future__ import annotations

import time
from urllib.parse import quote_plus

from ..config import save_alias
from ..desktop import ActionError, NeedsConfirmation
from ..nlu.normalize import clean_typed_text, compact
from ..nlu.router import Match
from ..policy.guard import Window
from . import apps as app_actions
from .calc import CalcError, calculate
from .sites import Site

_HANDLERS = {}
BROWSERS = {
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe",
}
UNDO_HINT = " · „rückgängig“ macht es ungeschehen"


def handler(*intents):
    def register(fn):
        _HANDLERS.update(dict.fromkeys(intents, fn))
        return fn

    return register


def run(ctl, match: Match, window: Window, confirmed: bool) -> str | None:
    fn = _HANDLERS.get(match.intent)
    if fn is None:
        raise ActionError(f"Den Befehl „{match.intent}“ gibt es nicht (commands.yaml prüfen)")
    return fn(ctl, match.slots, window, confirmed)


def describe(match: Match) -> str:
    questions = {
        "shutdown": "PC wirklich herunterfahren?",
        "restart": "PC wirklich neu starten?",
        "logoff": "Wirklich abmelden?",
        "delete": "Auswahl wirklich löschen?",
        "send": "Wirklich absenden?",
    }
    return questions.get(match.slots.get("op", ""), questions.get(match.intent, "Wirklich ausführen?"))


# Apps und Fenster ---------------------------------------------------------------


@handler("open_app")
def open_app(ctl, slots, window, confirmed):
    target = ctl.target(slots["app"])
    return _open_site(ctl, target) if isinstance(target, Site) else app_actions.open_app(ctl.desktop, target)


@handler("open_site")
def open_site(ctl, slots, window, confirmed):
    site = ctl.sites.find(slots["site"])
    if site is None:
        raise ActionError(f"Die Website „{slots['site']}“ kenne ich nicht. Sag „suche nach {slots['site']}“.")
    return _open_site(ctl, site)


def _open_site(ctl, site: Site) -> str:
    ctl.desktop.open(site.url)
    return f"{site.name} wird im Browser geöffnet"


@handler("switch_app")
def switch_app(ctl, slots, window, confirmed):
    app = ctl.target(slots["app"])
    if isinstance(app, Site):
        return _open_site(ctl, app)
    target = app_actions.find_window(ctl.desktop, app)
    if not target:
        raise ActionError(f"{app.name} läuft gerade nicht")
    if not ctl.desktop.activate(target.handle):
        raise ActionError("Windows lässt den Fensterwechsel nicht zu")
    return app.name


@handler("close_app")
def close_app(ctl, slots, window, confirmed):
    app = ctl.apps.resolve(slots["app"])
    target = app_actions.find_window(ctl.desktop, app)
    if not target:
        raise ActionError(f"{app.name} läuft gerade nicht")
    if ctl.guard.is_blocked_window(target):
        raise ActionError(f"{app.name} ist per Sprache gesperrt")
    if ctl.guard.is_dj_mode(target) and not confirmed:
        raise NeedsConfirmation(f"{app.name} wirklich schließen?")
    ctl.desktop.window_op(target.handle, "close")
    return f"{app.name} wird geschlossen"


@handler("window")
def window_op(ctl, slots, window, confirmed):
    ctl.desktop.window_op(window.handle, slots["op"])
    return "Fenster wird geschlossen" if slots["op"] == "close" else None


@handler("reload_apps")
def reload_apps(ctl, slots, window, confirmed):
    return f"{ctl.apps.load(force=True)} Programme gefunden"


@handler("learn_alias")
def learn_alias(ctl, slots, window, confirmed):
    alias = slots["alias"].strip()
    if len(compact(alias)) < 3:
        raise ActionError("Der neue Name ist zu kurz")
    app = ctl.target(slots["app"])
    save_alias(alias.lower(), app.name)
    ctl.apps.learned[compact(alias)] = app.name
    return f"Gemerkt: „{alias}“ heißt {app.name}"


# Schreiben -------------------------------------------------------------------------


def _write(ctl, text: str, window: Window) -> None:
    if not window.handle:
        raise ActionError("Klick zuerst in das Feld, in das ich schreiben soll")
    typing = ctl.settings["typing"]
    if len(text) >= typing["clipboard_from_chars"] and ctl.desktop.paste_text(text, window.handle):
        return
    ctl.desktop.type_text(text, window.handle, tuple(typing["newline_key"].split("+")))


@handler("type_text")
def type_text(ctl, slots, window, confirmed):
    _write(ctl, clean_typed_text(slots["text"]), window)
    return "Geschrieben" + UNDO_HINT


@handler("dictated_text")
def dictated_text(ctl, slots, window, confirmed):
    text = slots["text"]
    _write(ctl, text if text.endswith("\n") else text + " ", window)


@handler("dictation")
def dictation(ctl, slots, window, confirmed):
    ctl.dictation = slots["active"]
    ctl.ui.status("ready")
    return "Diktat läuft. „Diktat beenden“ schaltet es aus." if ctl.dictation else "Diktat beendet"


@handler("undo")
def undo(ctl, slots, window, confirmed):
    ctl.desktop.press("ctrl", "z")
    return "Rückgängig"


# Rechnen -----------------------------------------------------------------------------


@handler("calculate")
def calc(ctl, slots, window, confirmed):
    try:
        result = calculate(slots["expr"])
    except CalcError as e:
        raise ActionError(str(e)) from e
    ctl.last_calc = result
    if ctl.settings["output"]["calc_clipboard"]:
        ctl.desktop.set_clipboard(result.plain)
    ctl.speak(f"{'ungefähr ' if not result.exact else ''}{result.plain}")
    if slots.get("show_in_calculator"):
        _show_in_calculator(ctl)
    return str(result)


@handler("show_in_calculator")
def show_in_calculator(ctl, slots, window, confirmed):
    if ctl.last_calc is None:
        raise ActionError("Es gibt noch kein Ergebnis")
    _show_in_calculator(ctl)


def _show_in_calculator(ctl) -> None:
    """Der Windows-Rechner nimmt keine Rechnung entgegen, also Ergebnis eintippen."""
    calculator = app_actions.App("Rechner", "ms-calculator:", set(), ["Calculator"])
    app_actions.open_app(ctl.desktop, calculator)
    for _ in range(50):
        front = ctl.desktop.foreground()
        if compact(front.title) in ("rechner", "calculator"):
            break
        time.sleep(0.1)
    else:
        raise ActionError("Der Windows-Rechner kam nicht in den Vordergrund")
    time.sleep(0.3)
    ctl.desktop.wait_modifiers_released()
    if "E" in ctl.last_calc.plain:
        raise ActionError("Die Zahl passt nicht in den Windows-Rechner")
    ctl.desktop.press("esc")
    ctl.desktop.type_text(ctl.last_calc.plain.lstrip("-"), front.handle)
    if ctl.last_calc.plain.startswith("-"):
        ctl.desktop.press("f9")


# Lautstärke, Medien, Browser -----------------------------------------------------------


@handler("volume")
def volume(ctl, slots, window, confirmed):
    op, desktop = slots["op"], ctl.desktop
    if op in ("mute", "unmute"):
        desktop.set_mute(op == "mute")
        return "Ton aus" if op == "mute" else "Ton an"
    if op == "set":
        level = slots["num"]
        if not 0 <= level <= 100:
            raise ActionError("Die Lautstärke geht von 0 bis 100 Prozent")
    else:
        level = max(0, min(100, desktop.get_volume() + (10 if op == "up" else -10)))
    desktop.set_volume(level)
    if level:
        desktop.set_mute(False)
    return f"Lautstärke {level} %"


@handler("media")
def media(ctl, slots, window, confirmed):
    ctl.desktop.press(f"media_{slots['op']}")


@handler("web_search")
def web_search(ctl, slots, window, confirmed):
    query = slots["text"].strip().rstrip(".?!")
    ctl.desktop.open("https://www.google.com/search?q=" + quote_plus(query))
    return f"Suche nach „{query}“"


@handler("browser")
def browser(ctl, slots, window, confirmed):
    if window.exe.lower() not in BROWSERS:
        raise ActionError("Dafür muss ein Browser im Vordergrund sein")
    keys = {
        "new_tab": ("ctrl", "t"), "close_tab": ("ctrl", "w"), "reopen_tab": ("ctrl", "shift", "t"),
        "back": ("alt", "left"), "forward": ("alt", "right"), "reload": ("f5",),
    }
    ctl.desktop.press(*keys[slots["op"]])
    return "Tab geschlossen · „Tab wiederherstellen“ holt ihn zurück" if slots["op"] == "close_tab" else None


@handler("scroll")
def scroll(ctl, slots, window, confirmed):
    op = slots["op"]
    if op in ("top", "bottom"):
        ctl.desktop.press("ctrl", "home" if op == "top" else "end")
    else:
        ctl.desktop.move_to_center(window.handle)
        ctl.desktop.scroll(5 if op == "up" else -5)


# Klicken ----------------------------------------------------------------------------------


@handler("show_numbers")
def show_numbers(ctl, slots, window, confirmed):
    return ctl.overlay.show_numbers(window)


@handler("show_grid")
def show_grid(ctl, slots, window, confirmed):
    ctl.overlay.show_grid(window)


@handler("hide_overlay")
def hide_overlay(ctl, slots, window, confirmed):
    ctl.overlay.hide()


@handler("refine_grid")
def refine_grid(ctl, slots, window, confirmed):
    ctl.overlay.refine(slots["num"], window)


@handler("click")
def click(ctl, slots, window, confirmed):
    return ctl.overlay.click(slots.get("num"), window, confirmed)


# Kritisch --------------------------------------------------------------------------------


@handler("power")
def power(ctl, slots, window, confirmed):
    if slots["op"] == "logoff":
        ctl.desktop.shutdown("/l")
        return None
    ctl.desktop.shutdown("/s" if slots["op"] == "shutdown" else "/r", "/t", "15")
    return "In 15 Sekunden ist Schluss. „Herunterfahren abbrechen“ stoppt es."


@handler("abort_shutdown")
def abort_shutdown(ctl, slots, window, confirmed):
    ctl.desktop.shutdown("/a")
    return "Herunterfahren abgebrochen"


@handler("delete")
def delete(ctl, slots, window, confirmed):
    ctl.desktop.press("delete")
    return "Gelöscht" + UNDO_HINT


@handler("send")
def send(ctl, slots, window, confirmed):
    ctl.desktop.press("enter")
    return "Abgesendet"


# Steuerung ---------------------------------------------------------------------------------


@handler("confirm")
def confirm(ctl, slots, window, confirmed):
    return "Es gibt nichts zu bestätigen"


@handler("cancel")
def cancel(ctl, slots, window, confirmed):
    ctl.cancel()


@handler("help")
def show_help(ctl, slots, window, confirmed):
    ctl.ui.show_widget(slots["visible"])
