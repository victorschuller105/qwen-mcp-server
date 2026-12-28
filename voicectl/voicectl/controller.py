"""Ablauf: Transkript → Router → Sicherheitsregeln → Aktion → Rückmeldung.

Läuft komplett in einem Worker-Thread. Hotkeys und Tray schicken nur Ereignisse.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .actions import handlers
from .actions.apps import App, find_window
from .actions.overlay_click import ClickOverlay
from .actions.sites import Site, Sites
from .desktop import ActionError, NeedsConfirmation
from .nlu import llm_fallback
from .nlu.normalize import apply_spoken_punctuation, is_hallucination
from .nlu.router import Match, Router
from .policy.guard import INPUT_INTENTS, Guard, Verdict, Window, effective_risk

_NEEDS_WINDOW = INPUT_INTENTS | {"show_numbers", "show_grid"}
_OPENS = {"open_app", "switch_app", "open_site", "web_search"}

log = logging.getLogger(__name__)


@dataclass
class Pending:
    match: Match
    window: Window
    question: str
    expires: float
    rest: list[Match] = field(default_factory=list)  # weitere Befehle aus demselben Satz


class Controller:
    def __init__(self, settings: dict, commands: dict, desktop, apps, ui, history=lambda *a: None,
                 speak: Callable[[str], None] = lambda text: None, clock=time.monotonic):
        self.settings, self.desktop, self.apps, self.ui = settings, desktop, apps, ui
        self.history, self.speak, self.clock = history, speak, clock
        self.router = Router(commands["commands"], commands.get("corrections"))
        self.commands = commands["commands"]
        self.sites = Sites(commands.get("websites") or {}, apps.learned)
        self.guard = Guard(settings["policy"])
        self.overlay = ClickOverlay(desktop, ui)
        self.dictation = False
        self.pending: Pending | None = None
        self.last_calc = None

    # Bestätigung ------------------------------------------------------------

    @property
    def awaiting_confirmation(self) -> bool:
        """Wird auch vom Tastatur-Hook gelesen: Dann gehört Enter voicectl."""
        p = self.pending
        return p is not None and self.clock() < p.expires

    def hold_confirmation(self) -> None:
        """Während die Antwort gesprochen und erkannt wird, läuft die Frist nicht ab."""
        if self.awaiting_confirmation:
            self.pending.expires = self.clock() + 60

    def expire_confirmation(self, force: bool = False) -> None:
        if self.pending and (force or not self.awaiting_confirmation):
            self.pending = None
            self.ui.toast("Abgebrochen", "info")

    def confirm(self) -> None:
        p, self.pending = self.pending, None
        if p is None or self.clock() >= p.expires:
            self.ui.toast("Es gibt nichts zu bestätigen", "info")
            return
        if self._execute(p.match, p.window, confirmed=True) and p.rest:
            self._run([p.match, *p.rest], p.window, start=1)

    def cancel(self) -> None:
        was_pending, self.pending = self.pending is not None, None
        self.overlay.hide()
        self.ui.toast("Abgebrochen" if was_pending else "Okay", "info")

    # Eingang -------------------------------------------------------------------

    def ignores(self, transcript: str) -> bool:
        """Beim Dauerzuhören: Gespräche nebenbei sind keine Befehle, deshalb hier nicht raten."""
        if self.pending or self.dictation:
            return False
        steps = self.router.plan(transcript, self.knows)
        return not steps or any(
            (m.risk > 0 and m.score < 100) or (m.intent == "open_site" and not self.sites.find(m.slots["site"]))
            for m in steps
        )

    def knows(self, name: str) -> bool:
        return self.apps.has(name) or self.sites.find(name) is not None

    def target(self, spoken: str) -> App | Site:
        """Installierte Programme mit genau diesem Namen gehen vor, dann Websites, dann ähnliche Programme."""
        site = None if self.apps.has(spoken) else self.sites.find(spoken)
        return site or self.apps.resolve(spoken)

    def is_final(self, transcript: str) -> bool:
        """Beim Dauerzuhören: harmloser, eindeutiger Befehl, der keine längere Sprechpause braucht."""
        if self.pending or self.dictation or is_hallucination(transcript):
            return False
        steps = self.router.plan(transcript, self.knows)
        if not steps or any(effective_risk(m.intent, m.risk) for m in steps):
            return False
        last = steps[-1]
        name = last.slots.get("app") or last.slots.get("site")
        if name:
            return last.score == 100 and self.knows(name)
        return self.router.is_complete(transcript, last) if len(steps) == 1 else False

    def handle(self, transcript: str, window: Window | None = None) -> None:
        """Ein erkanntes Transkript verarbeiten. window = Vordergrund beim Tastendruck."""
        window = window if window is not None else self.desktop.foreground()
        if is_hallucination(transcript):
            self.expire_confirmation(force=True)
            return
        match = self.router.route(transcript)

        if self.pending is not None:
            # Alles außer einem klaren „bestätigen“ bricht die offene Frage ab.
            if match and match.intent == "confirm" and match.score == 100:
                self.history(transcript, "confirm")
                self.confirm()
                return
            self.pending = None
            if match is None or match.intent in ("cancel", "confirm"):
                self.history(transcript, "cancel")
                self.ui.toast("Abgebrochen", "info")
                return

        if self.dictation and not (match and match.intent in ("dictation", "undo")):
            text = apply_spoken_punctuation(transcript)
            if text:
                self.history(transcript, "dictated_text")
                self._execute(Match("dictated_text", {"text": text}, 1), window)
            return

        steps = self.router.plan(transcript, self.knows)
        if not steps and self.settings["llm"]["enabled"]:
            self._ask_llm(transcript, window)
            return
        if not steps:
            self.history(transcript, "-")
            self.ui.toast(f"Nicht verstanden: „{transcript}“", "error")
            return
        self.history(transcript, ",".join(m.intent for m in steps))
        self._run(steps, window)

    def _run(self, steps: list[Match], window: Window, start: int = 0) -> None:
        """Befehle eines Satzes der Reihe nach. Nach einem Fehler ist Schluss."""
        if any(effective_risk(m.intent, m.risk) >= 3 for m in steps):
            steps, start = [m for m in steps if effective_risk(m.intent, m.risk) >= 3][:1], 0
        for i in range(start, len(steps)):
            if i:
                try:
                    if steps[i].intent in _NEEDS_WINDOW and steps[i - 1].intent in _OPENS:
                        self._wait_for(steps[i - 1])
                    window = self.desktop.foreground()
                except ActionError as e:
                    self.ui.toast(str(e), "error")
                    return
            if not self._execute(steps[i], window):
                return
            if self.pending:
                self.pending.rest = steps[i + 1:]
                return

    def _wait_for(self, opened: Match) -> None:
        """Bis das gerade geöffnete Fenster vorne ist, sonst ginge der nächste Befehl ins falsche."""
        name = opened.slots.get("app") or opened.slots.get("site")
        target = self.target(name) if name else None
        for _ in range(80):
            front = self.desktop.foreground()
            if isinstance(target, App):
                window = find_window(self.desktop, target)
                if front.exe.lower() in target.exes or (window and window.handle == front.handle):
                    return
            elif front.exe.lower() in handlers.BROWSERS:
                time.sleep(1.5)  # die Seite braucht einen Moment
                return
            time.sleep(0.1)
        raise ActionError("Das Fenster ist noch nicht vorne. Sag den nächsten Befehl bitte noch einmal.")

    def _ask_llm(self, transcript: str, window: Window) -> None:
        try:
            matches = llm_fallback.ask(transcript, self.settings["llm"])
        except (OSError, ValueError) as e:
            log.warning("LLM-Fallback nicht erreichbar: %s", e)
            matches = []
        self.history(transcript, "llm:" + ",".join(m.intent for m in matches))
        if not matches:
            self.ui.toast(f"Nicht verstanden: „{transcript}“", "error")
        for m in matches:
            if not self._execute(m, window) or self.pending:
                return  # nach einem Fehler nicht blind weitermachen
            window = self.desktop.foreground()

    # Ausführung -------------------------------------------------------------------

    def _execute(self, match: Match, window: Window, confirmed: bool = False) -> bool:
        decision = self.guard.check(match.intent, match.risk, window)
        if decision.verdict is Verdict.BLOCK:
            self.ui.toast(decision.reason, "error")
            return False
        if decision.verdict is Verdict.CONFIRM and not confirmed:
            self._ask(match, window, handlers.describe(match))
            return True
        try:
            if match.intent in INPUT_INTENTS:
                self.desktop.wait_modifiers_released()
                now = self.desktop.foreground()
                if now.handle != window.handle:
                    raise ActionError("Das Fenster hat gewechselt, ich habe nichts ausgeführt")
                # Gleiches Browserfenster, aber inzwischen ein gesperrter Tab?
                decision = self.guard.check(match.intent, match.risk, now)
                if decision.verdict is Verdict.BLOCK:
                    raise ActionError(decision.reason)
            message = handlers.run(self, match, window, confirmed)
        except NeedsConfirmation as e:
            self._ask(match, window, e.question)
            return True
        except ActionError as e:
            self.ui.toast(str(e), "error")
            return False
        except Exception:
            log.exception("Fehler bei %s", match.intent)
            self.ui.toast("Das hat nicht geklappt. Details stehen im Protokoll.", "error")
            return False
        if message:
            self.ui.toast(message, "ok")
        return True

    def _ask(self, match: Match, window: Window, question: str) -> None:
        seconds = self.settings["policy"]["confirm_seconds"]
        self.pending = Pending(match, window, question, self.clock() + seconds)
        self.ui.toast(f"{question}\nSag „bestätigen“ oder drück Enter. Esc bricht ab.", "confirm", seconds)
