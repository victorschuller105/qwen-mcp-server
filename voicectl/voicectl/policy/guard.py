"""Sicherheitsregeln: Risikostufen, DJ-Modus, gesperrte Apps, Klickziele.

Die Grenzen hier gelten unabhängig von commands.yaml und auch für den LLM-Fallback.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

# Lassen sich per Konfiguration verschärfen, aber nicht senken.
MIN_RISK = {"power": 2, "delete": 2, "send": 2, "forbidden": 3}

# Diese Intents senden Tasten, Text, Klicks oder Befehle an das Vordergrundfenster.
INPUT_INTENTS = {
    "type_text", "undo", "browser", "scroll", "click", "delete", "send", "window", "dictated_text",
}

_FORBIDDEN_TARGET = re.compile(
    r"\b(?:jetzt )?(?:ver)?kaufen\b|\bbezahlen\b|\bzahlungspflichtig\b|\bzur kasse\b|\büberweis\w*|"
    r"\border\b|\bbestellen\b|\bbestellung (?:aufgeben|abschicken)\b|\bbuy\b|\bsell\b|\bpay\b|"
    r"\bcheckout\b|\bplace order\b",
    re.IGNORECASE,
)
_CRITICAL_TARGET = re.compile(
    r"\b(?:ab)?senden\b|\babschicken\b|\bsend\b|\bsubmit\b|\b(?:endgültig )?löschen\b|\bdelete\b|"
    r"\bentfernen\b|\bremove\b|\bherunterfahren\b|\bneu starten\b|\bdeinstallieren\b|\buninstall\b|"
    r"\babmelden\b|\bformatieren\b|\bzurücksetzen\b",
    re.IGNORECASE,
)


class Verdict(Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    BLOCK = "block"


@dataclass(frozen=True)
class Window:
    """Schnappschuss des Vordergrundfensters."""

    handle: int = 0
    title: str = ""
    exe: str = ""
    elevated: bool = False


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str = ""


def effective_risk(intent: str, configured: int) -> int:
    return max(configured, MIN_RISK.get(intent, 0))


class Guard:
    def __init__(self, policy: dict):
        self.dj_apps = {a.lower() for a in policy["dj_mode_apps"]}
        self.dj_intents = set(policy["dj_mode_intents"])
        self.blocked_apps = {a.lower() for a in policy["blocked_apps"]}
        titles = [re.escape(t) for t in policy["blocked_titles"] if t.strip()]
        self.blocked_titles = re.compile(rf"(?<!\w)(?:{'|'.join(titles)})(?!\w)", re.I) if titles else None

    def is_blocked_window(self, w: Window) -> bool:
        return w.exe.lower() in self.blocked_apps or bool(
            self.blocked_titles and self.blocked_titles.search(w.title)
        )

    def is_dj_mode(self, w: Window) -> bool:
        return w.exe.lower() in self.dj_apps

    def check(self, intent: str, risk: int, window: Window) -> Decision:
        risk = effective_risk(intent, risk)
        if risk >= 3:
            return Decision(Verdict.BLOCK, "Kaufen, Bezahlen und Orders gehen nur von Hand")
        if self.is_dj_mode(window) and intent not in self.dj_intents:
            return Decision(Verdict.BLOCK, "DJ-Modus: Dieser Befehl ist gerade gesperrt")
        if intent in INPUT_INTENTS:
            if self.is_blocked_window(window):
                return Decision(Verdict.BLOCK, "In diesem Programm sind Eingaben per Sprache gesperrt")
            if window.elevated:
                return Decision(
                    Verdict.BLOCK, "Dieses Fenster läuft als Administrator und nimmt keine Eingaben an"
                )
        return Decision(Verdict.CONFIRM if risk == 2 else Verdict.ALLOW)

    @staticmethod
    def check_click_target(name: str) -> Decision:
        """Auch ein Klick kann kaufen oder absenden, deshalb zählt die Beschriftung."""
        if _FORBIDDEN_TARGET.search(name):
            return Decision(Verdict.BLOCK, f"„{name[:40]}“ geht nur von Hand")
        if _CRITICAL_TARGET.search(name):
            return Decision(Verdict.CONFIRM)
        return Decision(Verdict.ALLOW)
