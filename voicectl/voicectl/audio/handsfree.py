"""Dauerhaftes Zuhören: zerlegt den Mikrofonton an Sprechpausen in einzelne Sätze."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import numpy as np

from ..desktop import ActionError
from .vad import RATE, Endpointer

_KEEP_S = 1.0  # so viel Vorlauf bleibt vor dem ersten Wort erhalten
_TAIL_S = 0.2  # Rest nach einem Satz, falls das nächste Wort gerade beginnt
_RESUMED = RATE // 10  # so viel neue Sprache heißt: Der Satz geht weiter


@dataclass(frozen=True)
class Heard:
    text: str
    since_speech: float  # Sekunden vom letzten Wort bis zum fertigen Text
    recognition: float  # davon reine Rechenzeit


def utterances(recorder, running: Callable[[], bool], idle: Callable[[bool], None],
               new_endpoint: Callable[[], Endpointer], limit_s: Callable[[], float],
               on_speech: Callable[[], None],
               recognise: Callable[[np.ndarray], tuple[str, bool]]) -> Iterator[Heard]:
    """Liefert die erkannten Sätze, solange running() gilt. Stille wird laufend verworfen.

    idle(speaking) wartet kurz und erledigt nebenbei Anfallendes, on_speech meldet den Satzanfang.
    recognise(audio) → (Text, steht fest). Es läuft schon in der Sprechpause. Steht der Befehl fest, wird der
    Rest der Pause übersprungen, spricht der Nutzer weiter, verfällt das Ergebnis.
    """
    recorder.start()
    try:
        endpoint, speaking, early = new_endpoint(), False, None
        while running():
            idle(speaking)
            if not recorder.alive():
                raise ActionError("Das Mikrofon ist weg. Ich höre nicht mehr zu.")
            audio, tail = recorder.audio(), _TAIL_S
            done = endpoint.finished(audio)
            if endpoint.last_speech is None:
                recorder.keep_last(_KEEP_S)
                continue
            if not speaking:
                speaking = True
                on_speech()
            if early and endpoint.last_speech - early[0] > _RESUMED:
                early = None
            too_long = len(audio) >= limit_s() * RATE
            pause = len(audio) - endpoint.last_speech
            if early is None and not done and not too_long and endpoint.early and pause >= endpoint.early:
                spoken_until, started = endpoint.last_speech, time.monotonic()
                text, final = recognise(audio)
                early = spoken_until, text, time.monotonic() - started
                audio = recorder.audio()
                pause = len(audio) - spoken_until
                resumed = endpoint.next_speech(audio, spoken_until + _RESUMED)
                if resumed is None:
                    done = final or pause >= endpoint.silence
                elif resumed - spoken_until >= endpoint.silence:
                    # Während der Erkennung kam nach einer echten Pause schon der nächste Satz.
                    tail, done = (len(audio) - resumed) / RATE + _TAIL_S, True
                else:
                    early = None
                    continue
            if not (done or too_long):
                continue
            if early:
                recorder.keep_last(tail)
                heard = Heard(early[1], pause / RATE, early[2])
            else:
                if done:
                    recorder.keep_last(_TAIL_S)
                else:
                    recorder.take()
                started = time.monotonic()
                text, _ = recognise(audio)
                seconds = time.monotonic() - started
                heard = Heard(text, pause / RATE + seconds, seconds)
            if not running():  # währenddessen ausgeschaltet
                return
            yield heard
            endpoint, speaking, early = new_endpoint(), False, None
    finally:
        recorder.stop()
