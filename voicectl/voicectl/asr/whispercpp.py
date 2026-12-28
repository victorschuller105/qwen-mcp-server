"""whisper.cpp für AMD-/Intel-GPUs: lokaler whisper-server, damit das Modell geladen bleibt."""

from __future__ import annotations

import atexit
import io
import json
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

import numpy as np

from . import COMMAND_PROMPT

# Kein System-Proxy: Audio bleibt auf diesem Rechner.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def to_wav(audio: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


class WhisperCppEngine:
    def __init__(self, settings: dict, hotwords: list[str], start: bool = True):
        self.port = int(settings["whispercpp_port"])
        self.beam_size = int(settings["beam_size"])
        self.prompt = f"{COMMAND_PROMPT} {', '.join(hotwords)}."
        self.description = "whisper.cpp"
        if start:
            self._start(settings["whispercpp_server"], settings["whispercpp_model"])

    def _start(self, server: str, model: str) -> None:
        for path, key in ((server, "whispercpp_server"), (model, "whispercpp_model")):
            if not Path(path).is_file():
                raise FileNotFoundError(f"{key}: Datei „{path}“ nicht gefunden")
        with socket.socket() as probe:  # nicht versehentlich an ein fremdes Programm senden
            if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                raise RuntimeError(f"Port {self.port} ist schon belegt (whispercpp_port ändern)")
        self.process = subprocess.Popen(
            [server, "-m", model, "-l", "de", "--host", "127.0.0.1", "--port", str(self.port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        atexit.register(self.process.kill)
        end = time.monotonic() + 120
        while time.monotonic() < end:
            if self.process.poll() is not None:
                raise RuntimeError("whisper-server hat sich beim Start beendet")
            try:
                _opener.open(f"http://127.0.0.1:{self.port}/", timeout=2).close()
                return
            except urllib.error.HTTPError:
                return
            except OSError:
                time.sleep(0.3)
        raise RuntimeError("whisper-server antwortet nicht")

    def transcribe(self, audio: np.ndarray, dictation: bool = False) -> str:
        fields = {
            "response_format": "json", "language": "de", "temperature": "0.0",
            "beam_size": "5" if dictation else str(self.beam_size),
        }
        if not dictation:
            fields["prompt"] = self.prompt
        boundary = uuid.uuid4().hex
        body = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
            for k, v in fields.items()
        )
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode() + to_wav(audio) + f"\r\n--{boundary}--\r\n".encode()
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/inference", body,
            {"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        with _opener.open(request, timeout=60) as response:
            return " ".join(json.load(response)["text"].split())
