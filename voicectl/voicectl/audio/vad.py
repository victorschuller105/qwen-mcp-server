"""Sprachanfang und -ende mit Silero VAD (ONNX-Modell aus faster-whisper, ohne PyTorch)."""

from __future__ import annotations

import numpy as np

RATE = 16000
FRAME = 512  # 32 ms
_THRESHOLD = 0.5


def speech_probabilities(audio: np.ndarray) -> np.ndarray:
    from faster_whisper.vad import get_vad_model

    padded = np.pad(audio, (0, -len(audio) % FRAME)).astype(np.float32)
    return np.asarray(get_vad_model()(padded)).reshape(-1) if len(padded) else np.zeros(0)


def trim(audio: np.ndarray, probabilities=speech_probabilities, pad_ms: int = 300) -> np.ndarray | None:
    """Stille am Rand abschneiden. None, wenn niemand gesprochen hat."""
    voiced = np.flatnonzero(probabilities(audio) > _THRESHOLD)
    if len(voiced) < 3:  # unter ~100 ms: Klicken, Husten, Tastengeräusch
        return None
    pad = RATE * pad_ms // 1000
    return audio[max(0, voiced[0] * FRAME - pad): (voiced[-1] + 1) * FRAME + pad]


class Endpointer:
    """Meldet, wenn nach gesprochenem Text lange genug Stille war."""

    WINDOW_S = 2.0

    def __init__(self, end_silence_ms: int, probabilities=speech_probabilities, early_ms: int = 0):
        self.early = RATE * early_ms // 1000  # ab hier darf die Erkennung schon anfangen, 0 = nie
        self.silence = RATE * end_silence_ms // 1000
        self.probabilities = probabilities
        self.last_speech: int | None = None

    def finished(self, audio: np.ndarray) -> bool:
        # Vor dem ersten Wort alles ansehen: Beim Dauerzuhören läuft während der Erkennung Ton auf
        start = 0 if self.last_speech is None else max(0, len(audio) - int(RATE * self.WINDOW_S))
        voiced = np.flatnonzero(self.probabilities(audio[start:]) > _THRESHOLD)
        if len(voiced):
            self.last_speech = start + int(voiced[-1] + 1) * FRAME
        return self.last_speech is not None and len(audio) - self.last_speech >= self.silence

    def next_speech(self, audio: np.ndarray, after: int) -> int | None:
        """Wo nach dieser Stelle wieder gesprochen wird."""
        voiced = np.flatnonzero(self.probabilities(audio[after:]) > _THRESHOLD)
        return after + int(voiced[0]) * FRAME if len(voiced) else None
