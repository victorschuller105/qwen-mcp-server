"""Ablauf: Transkript → Router → Sicherheitsregeln → Aktion → Rückmeldung.

Läuft komplett in einem Worker-Thread. Hotkeys und Tray schicken nur Ereignisse.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from .actions import handlers
from .actions.overlay_click import ClickOverlay
from .desktop import ActionError, NeedsConfirmation
from .nlu import llm_fallback
from .nlu.normalize import apply_spoken_punctuation, is_hallucination
from .nlu.router import Match, Router
from .policy.guard import INPUT_INTENTS, Guard, Verdict, Window

log = logging.getLogger(__name__)


@dataclass
class Pending:
    match: Match
    window: Window
    question: str
    expires: float


class Controller:
    def __init__(self, settings: dict, commands: dict, desktop, apps, ui, history=lambda *a: None,
                 speak: Callable[[str], None] = lambda text: None, clock=time.monotonic):
        self.settings, self.desktop, self.apps, self.ui = settings, desktop, apps, ui
        self.history, self.speak, self.clock = history, speak, clock
        self.router = Router(commands["commands"], commands.get("corrections"))
        self.commands = commands["commands"]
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
        self._execute(p.match, p.window, confirmed=True)

    def cancel(self) -> None:
        was_pending, self.pending = self.pending is not None, None
        self.overlay.hide()
        self.ui.toast("Abgebrochen" if was_pending else "Okay", "info")

    # Eingang -------------------------------------------------------------------

    def ignores(self, transcript: str) -> bool:
        """Beim Dauerzuhören: Gespräche nebenbei sind keine Befehle, deshalb hier nicht raten."""
        if self.pending or self.dictation:
            return False
        match = self.router.route(transcript)
        return match is None or (match.risk > 0 and match.score < 100)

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

        if match is None and self.settings["llm"]["enabled"]:
            self._ask_llm(transcript, window)
            return
        if match is None:
            self.history(transcript, "-")
            self.ui.toast(f"Nicht verstanden: „{transcript}“", "error")
            return
        self.history(transcript, match.intent)
        self._execute(match, window)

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
