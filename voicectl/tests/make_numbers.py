"""Simulierte Aufnahme „eins, zwei, … hundertachtzig“ für den Kalibrierungstest."""

import sys
from pathlib import Path

import numpy as np
from huggingface_hub import hf_hub_download
from piper import PiperVoice
from test_numbers_de import spell

from voicectl.asr.whispercpp import to_wav
from voicectl.audio.capture import resample

files = [hf_hub_download("rhasspy/piper-voices", f"de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx{x}")
         for x in ("", ".json")]
voice = PiperVoice.load(*files)
parts = []
for n in range(1, 181):
    chunks = list(voice.synthesize(spell(n)))
    audio = np.concatenate([c.audio_float_array for c in chunks])
    parts += [resample(audio, chunks[0].sample_rate), np.zeros(8000, np.float32)]
Path(sys.argv[1]).write_bytes(to_wav(np.concatenate(parts)))
