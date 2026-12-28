"""Vorlesen mit der Windows-Stimme (SAPI). Nur im Worker-Thread verwenden."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


class Speaker:
    def __init__(self) -> None:
        import comtypes.client

        self._voice = comtypes.client.CreateObject("SAPI.SpVoice")
        german = self._voice.GetVoices("Language=407")
        if german.Count:
            self._voice.Voice = german.Item(0)
        else:
            log.warning("Keine deutsche Windows-Stimme installiert")

    def __call__(self, text: str) -> None:
        try:
            self._voice.Speak(text, 1 | 2)  # asynchron, vorherige Ausgabe abbrechen
        except Exception:
            log.exception("Vorlesen fehlgeschlagen")
