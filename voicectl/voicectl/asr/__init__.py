"""Spracherkennung. Alle Engines: transcribe(audio, dictation) -> str."""

from __future__ import annotations

from typing import Protocol

import numpy as np

# Nur Vokabular, keine ausführbaren Sätze: Bei Lärm gibt Whisper den Prompt manchmal als
# Transkript zurück, und dann darf daraus kein Befehl entstehen (siehe test_prompt_is_inert).
COMMAND_PROMPT = (
    "Wortliste: Fenster, Lautstärke, Nummern, Raster, Klick, Tab, Diktat, lauter, leiser, plus, minus, mal, "
    "geteilt durch, Prozent, scroll, maximiere, schließe, öffne, rechne, schreibe."
)


class Engine(Protocol):
    description: str

    def transcribe(self, audio: np.ndarray, dictation: bool = False) -> str: ...


def create_engine(settings: dict, hotwords: list[str], notify=lambda text: None) -> Engine:
    kind = settings["engine"]
    if kind == "whispercpp" or (kind == "auto" and settings["whispercpp_server"]):
        from .whispercpp import WhisperCppEngine

        return WhisperCppEngine(settings, hotwords)
    if kind not in ("auto", "faster-whisper"):
        raise ValueError(f"Unbekannte Spracherkennung: {kind}")
    from .whisper_engine import FasterWhisperEngine

    return FasterWhisperEngine(settings, hotwords, notify)
