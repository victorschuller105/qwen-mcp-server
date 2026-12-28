"""Dauerhaftes Zuhören: zerlegt den Mikrofonton an Sprechpausen in einzelne Sätze."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import numpy as np

from ..desktop import ActionError
from .vad import RATE, Endpointer

_KEEP_S = 1.0  # so viel Vorlauf bleibt vor dem ersten Wort erhalten


def utterances(recorder, running: Callable[[], bool], idle: Callable[[bool], None],
               new_endpoint: Callable[[], Endpointer], limit_s: Callable[[], float],
               on_speech: Callable[[], None]) -> Iterator[np.ndarray]:
    """Liefert je Satz eine Aufnahme, solange running() gilt. Stille wird laufend verworfen.

    idle(speaking) wartet kurz und erledigt nebenbei Anfallendes, on_speech meldet den Satzanfang.
    """
    recorder.start()
    try:
        endpoint, speaking = new_endpoint(), False
        while running():
            idle(speaking)
            if not recorder.alive():
                raise ActionError("Das Mikrofon ist weg. Ich höre nicht mehr zu.")
            audio = recorder.audio()
            done = endpoint.finished(audio)
            if endpoint.last_speech is None:
                recorder.keep_last(_KEEP_S)
                continue
            if not speaking:
                speaking = True
                on_speech()
            if done or len(audio) >= limit_s() * RATE:
                yield recorder.take()
                endpoint, speaking = new_endpoint(), False
    finally:
        recorder.stop()
