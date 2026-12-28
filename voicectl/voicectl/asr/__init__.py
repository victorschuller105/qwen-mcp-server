"""Spracherkennung. Alle Engines: transcribe(audio, dictation) -> str."""

from __future__ import annotations

from typing import Protocol

import numpy as np

COMMAND_PROMPT = (
    "Öffne Rekordbox. Schreibe Hallo. Rechne 38 minus 9. Schließe das Fenster. Lautstärke 30 Prozent."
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
