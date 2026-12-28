"""Mikrofonaufnahme. Offen nur, solange aufgenommen wird, und nur im RAM."""

from __future__ import annotations

import threading

import numpy as np

from ..desktop import ActionError
from .vad import RATE


class Recorder:
    def __init__(self, device: int | str | None = None):
        self.device = device
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream = None
        self._rate = RATE

    def start(self) -> None:
        import sounddevice as sd

        with self._lock:
            self._chunks = []

        def callback(data, _frames, _time, _status):
            with self._lock:
                self._chunks.append(data[:, 0].copy())

        # Manche Geräte (WASAPI) können kein 16 kHz, dann in Gerätefrequenz aufnehmen.
        error: Exception | None = None
        for rate in (RATE, None):
            try:
                self._rate = rate or int(sd.query_devices(self.device, "input")["default_samplerate"])
                self._stream = sd.InputStream(
                    samplerate=self._rate, channels=1, dtype="float32", device=self.device, callback=callback
                )
                self._stream.start()
                return
            except (sd.PortAudioError, ValueError) as e:
                self.close()
                error = e
        raise ActionError("Kein Mikrofon gefunden oder der Zugriff ist in Windows gesperrt") from error

    def audio(self) -> np.ndarray:
        with self._lock:
            data = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
        return data if self._rate == RATE else resample(data, self._rate)

    def alive(self) -> bool:
        return self._stream is not None and self._stream.active

    def keep_last(self, seconds: float) -> None:
        """Älteres verwerfen, damit beim Dauerzuhören nichts anwächst."""
        with self._lock:
            total = sum(map(len, self._chunks))
            while self._chunks and total - len(self._chunks[0]) >= seconds * self._rate:
                total -= len(self._chunks.pop(0))

    def take(self) -> np.ndarray:
        """Bisheriges abholen und weiter aufnehmen."""
        with self._lock:
            chunks, self._chunks = self._chunks, []
        data = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
        return data if self._rate == RATE else resample(data, self._rate)

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None

    def stop(self) -> np.ndarray:
        self.close()
        data = self.audio()
        with self._lock:
            self._chunks = []
        return data


def resample(data: np.ndarray, rate: int) -> np.ndarray:
    """Auf 16 kHz bringen, mit einfachem gleitendem Mittel gegen Aliasing."""
    if rate == RATE or not len(data):
        return data.astype(np.float32)
    width = max(1, round(rate / RATE))
    smooth = np.convolve(data, np.ones(width) / width, mode="same")
    positions = np.arange(0, len(data), rate / RATE)
    return np.interp(positions, np.arange(len(data)), smooth).astype(np.float32)


def load_file(path) -> np.ndarray:
    """wav, mp3, m4a, ogg … als 16 kHz mono. Ersetzt faster_whisper.decode_audio, das an PyAV 19 scheitert."""
    import av

    resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
    chunks = []
    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise ActionError("Die Datei enthält keinen Ton")
            for frame in container.decode(audio=0):
                chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
            chunks += [f.to_ndarray().reshape(-1) for f in resampler.resample(None)]
    except av.error.FFmpegError as e:
        raise ActionError("Die Datei lässt sich nicht als Aufnahme lesen") from e
    return np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
