"""faster-whisper: GPU mit large-v3-turbo, sonst CPU mit small."""

from __future__ import annotations

import importlib.util
import logging
import os
from pathlib import Path

import numpy as np

from . import COMMAND_PROMPT

log = logging.getLogger(__name__)


def _add_cuda_dlls() -> None:
    """CUDA-Bibliotheken aus den nvidia-Paketen für CTranslate2 auffindbar machen."""
    spec = importlib.util.find_spec("nvidia")
    for root in (spec.submodule_search_locations or []) if spec else []:
        for folder in Path(root).glob("*/bin"):
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(folder))


def _has_cuda() -> bool:
    import ctranslate2

    try:
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


class FasterWhisperEngine:
    def __init__(self, settings: dict, hotwords: list[str], notify=lambda text: None):
        self.beam_size = int(settings["beam_size"])
        self.hotwords = ", ".join(hotwords) or None
        _add_cuda_dlls()
        device = settings["device"]
        if device == "auto":
            device = "cuda" if _has_cuda() else "cpu"
        try:
            self._load(settings, device, notify)
        except Exception:
            if device != "cuda" or settings["device"] == "cuda":
                raise
            # Karte vorhanden, aber Treiber, DLLs oder Speicher reichen nicht.
            log.exception("GPU nicht nutzbar, weiter auf der CPU")
            notify("Die Grafikkarte ist nicht nutzbar, ich rechne auf dem Prozessor")
            self._load(settings, "cpu", notify)

    def _load(self, settings: dict, device: str, notify) -> None:
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model

        name = settings["model"]
        if name == "auto":
            name = "large-v3-turbo" if device == "cuda" else "small"
        compute = settings["compute_type"]
        if compute == "auto":
            compute = "int8_float16" if device == "cuda" else "int8"
        path = name
        if not Path(name).is_dir():
            try:  # nach dem ersten Start ohne jede Netzverbindung
                path = download_model(name, local_files_only=True)
            except Exception:
                notify(f"Das Sprachmodell „{name}“ wird einmalig heruntergeladen. Das kann dauern.")
                path = download_model(name)
        self.model = WhisperModel(path, device=device, compute_type=compute)
        self.description = f"{Path(name).name} auf {'GPU' if device == 'cuda' else 'CPU'} ({compute})"
        self.transcribe(np.zeros(16000, np.float32))  # aufwärmen, deckt auch fehlende CUDA-DLLs auf

    def transcribe(self, audio: np.ndarray, dictation: bool = False) -> str:
        segments, _ = self.model.transcribe(
            audio,
            language="de",
            beam_size=5 if dictation else self.beam_size,
            initial_prompt=None if dictation else COMMAND_PROMPT,
            hotwords=self.hotwords,
            condition_on_previous_text=False,
            without_timestamps=not dictation,
            temperature=[0.0, 0.2, 0.4] if dictation else 0.0,
        )
        kept = [s.text for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)]
        return "".join(kept).strip()
