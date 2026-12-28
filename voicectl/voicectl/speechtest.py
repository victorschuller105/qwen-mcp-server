"""Sprachtest: gesprochene Testsätze durch Erkennung und Router schicken, nichts ausführen.

    voicectl-cli --sprachtest                  selbst einsprechen (Mikrofon)
    python -m voicectl.speechtest --synthetisch   simulierte Stimmen (braucht piper-tts)

Die simulierten Stimmen unterscheiden sich in Sprecher, Tempo, Tonhöhe und Störgeräusch.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import yaml

from .actions.apps import AppIndex
from .actions.calc import CalcError, calculate
from .asr import create_engine
from .audio.capture import Recorder, resample
from .audio.vad import RATE, trim
from .config import cache_dir, load_commands, load_settings
from .desktop import ActionError
from .nlu.normalize import is_hallucination
from .nlu.router import Router

CORPUS = Path(__file__).with_name("speech_corpus.yaml")
# (Stimme, Sprechernummer, Name im Bericht). Die Mehrsprecher-Stimme de_DE-mls fehlt absichtlich:
# Sie klingt so verwaschen, dass auch large-v3-turbo nur etwa 5 % versteht.
_MOOD = "de_DE-thorsten_emotional-medium"
VOICES = [
    ("de_DE-thorsten-medium", None, "Mann 1"), ("de_DE-kerstin-low", None, "Frau 1"),
    ("de_DE-karlsson-low", None, "Mann 2"), ("de_DE-ramona-low", None, "Frau 2"),
    ("de_DE-pavoque-low", None, "Mann 3"), ("de_DE-eva_k-x_low", None, "Frau 3"),
    (_MOOD, 1, "wütend"), (_MOOD, 3, "betrunken"), (_MOOD, 4, "neutral"), (_MOOD, 5, "schläfrig"),
    (_MOOD, 6, "überrascht"), (_MOOD, 7, "geflüstert"),
]
# (Name, Tempo, Tonhöhe, Rauschabstand in dB)
STYLES = [
    ("normal", 1.0, 1.0, None), ("schnell", 1.35, 1.0, None), ("langsam", 0.75, 1.0, None),
    ("tief", 1.0, 0.88, None), ("hoch", 1.0, 1.14, None), ("Rauschen", 1.0, 1.0, 12), ("Musik", 1.0, 1.0, 10),
]


def words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


class Judge:
    """Vergleicht ein Transkript mit der Erwartung, ohne etwas auszuführen."""

    def __init__(self) -> None:
        commands = load_commands()
        self.router = Router(commands["commands"], commands["corrections"])
        self.apps = AppIndex(commands["apps"], commands["learned"], Path())
        self.hotwords = self.apps.hotwords()

    def problem(self, transcript: str, expected: dict) -> str | None:
        """None = richtig, sonst eine kurze Beschreibung der Abweichung."""
        match = None if is_hallucination(transcript) else self.router.route(transcript)
        got = match.intent if match else None
        if got != expected["intent"]:
            return f"{got or 'kein Befehl'} statt {expected['intent'] or 'kein Befehl'}"
        if "app" in expected:
            try:
                app = self.apps.resolve(match.slots["app"])
            except ActionError as e:
                return str(e)
            if expected["app"] not in app.aliases:
                return f"App {app.name}"
        if "value" in expected:
            try:
                value = calculate(match.slots["expr"]).plain
            except CalcError as e:
                return str(e)
            if value != expected["value"]:
                return f"Ergebnis {value} statt {expected['value']}"
        if "num" in expected and match.slots.get("num") != expected["num"]:
            return f"Zahl {match.slots.get('num')} statt {expected['num']}"
        if "text" in expected and words(match.slots["text"]) != expected["text"]:
            return f"Text „{match.slots['text']}“"
        return None


def alter(audio: np.ndarray, pitch: float, snr: float | None, music: bool, seed: int) -> np.ndarray:
    """Tonhöhe verschieben (das Tempo gleicht die Synthese aus) und Störgeräusch zumischen."""
    if pitch != 1.0:
        audio = np.interp(np.arange(0, len(audio) - 1, pitch), np.arange(len(audio)), audio)
    rng = np.random.default_rng(seed)
    audio = np.concatenate([np.zeros(RATE // 4), audio, np.zeros(RATE // 2)])
    if snr is not None:
        t = np.arange(len(audio)) / RATE
        if music:  # Bassdrum im Viertakt bei 126 BPM plus Akkord
            beat = (t * 126 / 60) % 1
            noise = np.sin(2 * np.pi * 55 * t) * np.exp(-beat * 9) * 2
            noise = noise + sum(np.sin(2 * np.pi * f * t) for f in (220, 277, 330)) * 0.3
        else:
            noise = rng.standard_normal(len(audio))
        gain = np.sqrt(np.mean(audio**2) / np.mean(noise**2) / 10 ** (snr / 10))
        audio = audio + noise * gain
    return np.clip(audio, -1, 1).astype(np.float32)


def synthetic(corpus: list[dict], clips: int, part: int = 1, parts: int = 1):
    """clips Aufnahmen, gleichmäßig über Sätze, Stimmen und Sprechweisen verteilt."""
    from huggingface_hub import hf_hub_download
    from piper import PiperVoice, SynthesisConfig

    loaded = {}
    # Teilerfremde Schrittweiten: Jeder Satz trifft über die Runden auf andere Kombinationen.
    for n, expected in zip(range(clips), itertools.cycle(corpus), strict=False):
        if n % parts != part - 1:
            continue
        round_ = n // len(corpus)
        name, speaker, label = VOICES[(n + round_ * 5) % len(VOICES)]
        style, tempo, pitch, snr = STYLES[(n * 3 + round_) % len(STYLES)]
        if name not in loaded:
            speaker_name, quality = name.split("-")[1:]
            folder = f"de/de_DE/{speaker_name}/{quality}"
            files = [hf_hub_download("rhasspy/piper-voices", f"{folder}/{name}.onnx{x}") for x in ("", ".json")]
            loaded[name] = PiperVoice.load(files[0], files[1])
        config = SynthesisConfig(speaker_id=speaker, length_scale=pitch / tempo)
        chunks = list(loaded[name].synthesize(expected.get("speak", expected["say"]), syn_config=config))
        audio = np.concatenate([c.audio_float_array for c in chunks])
        audio = resample(audio, chunks[0].sample_rate)
        yield expected, label, style, alter(audio, pitch, snr, style == "Musik", n)


def microphone(corpus: list[dict], device):
    recorder = Recorder(device)
    print("Lies jeden Satz vor. Enter startet, Enter beendet. Leer lassen und „w“ überspringt.\n")
    for i, expected in enumerate(corpus, 1):
        if input(f"[{i}/{len(corpus)}] {expected['say']}   (Enter) ").strip().lower() == "w":
            continue
        recorder.start()
        try:
            input("   ● Aufnahme läuft … (Enter) ")
        finally:
            audio = recorder.stop()
        yield expected, "du", "Mikrofon", audio


def run(source, engine, judge: Judge, save_to: Path | None = None) -> list[dict]:
    results = []
    for n, (expected, voice, style, audio) in enumerate(source):
        started = time.perf_counter()
        speech = trim(audio)
        transcript = engine.transcribe(speech) if speech is not None else ""
        ms = (time.perf_counter() - started) * 1000
        problem = judge.problem(transcript, expected)
        results.append({"say": expected["say"], "voice": voice, "style": style, "transcript": transcript,
                        "ms": round(ms), "problem": problem, "dialect": expected.get("style") == "dialekt",
                        "expected": expected["intent"]})
        mark = "ok    " if problem is None else "FEHLER"
        print(f"{mark} {ms:5.0f} ms  {voice:10} {style:9} „{transcript}“" + (f"  → {problem}" if problem else ""),
              flush=True)
        if save_to:
            from .asr.whispercpp import to_wav

            save_to.mkdir(parents=True, exist_ok=True)
            (save_to / f"{n:03}.wav").write_bytes(to_wav(audio))
    return results


def summary(results: list[dict], engine_name: str) -> str:
    def rate(rows):
        good = sum(r["problem"] is None for r in rows)
        return f"{good}/{len(rows)} ({100 * good / len(rows):.0f} %)"

    lines = [f"## Sprachtest: {engine_name}", "", f"**Richtig verstanden: {rate(results)}** · "
             f"Median {statistics.median(r['ms'] for r in results):.0f} ms je Befehl", ""]
    wrong_action = [r for r in results if r["problem"] and "kein Befehl statt" not in r["problem"]]
    lines += [f"Falsche statt fehlender Aktion: {len(wrong_action)}", ""]
    for title, key in (("Sprechweise", "style"), ("Stimme", "voice"), ("Dialekt", "dialect")):
        groups = defaultdict(list)
        for r in results:
            groups[r[key]].append(r)
        lines += [f"| {title} | richtig |", "|---|---|"]
        lines += [f"| {'ja' if g is True else 'nein' if g is False else g} | {rate(rows)} |"
                  for g, rows in groups.items()] + [""]
    failures = [r for r in results if r["problem"]]
    if failures:
        lines += ["| Gesprochen | Verstanden | Problem | Stimme |", "|---|---|---|---|"]
        lines += [f"| {r['say']} | {r['transcript']} | {r['problem']} | {r['voice']}, {r['style']} |"
                  for r in failures]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="speechtest", description=__doc__.split("\n")[0])
    parser.add_argument("--synthetisch", action="store_true", help="simulierte Stimmen statt Mikrofon")
    parser.add_argument("--anzahl", type=int, default=246, help="Zahl der simulierten Aufnahmen")
    parser.add_argument("--teil", default="1/1", help="nur ein Teil der Aufnahmen, z. B. 2/3 für parallele Läufe")
    parser.add_argument("--modell", help="Whisper-Modell, sonst das aus den Einstellungen")
    parser.add_argument("--behalten", type=Path, metavar="ORDNER", help="Aufnahmen als WAV speichern")
    parser.add_argument("--bericht", type=Path, help="Bericht als Markdown, Rohdaten daneben als JSON")
    parser.add_argument("--mindestens", type=float, default=0, help="Mindestquote in Prozent, sonst Fehlercode")
    args = parser.parse_args(argv)

    corpus = yaml.safe_load(CORPUS.read_text(encoding="utf-8"))
    settings, judge = load_settings(), Judge()
    if args.modell:
        settings["asr"]["model"] = args.modell
    engine = create_engine(settings["asr"], judge.hotwords, print)
    print(f"Erkennung: {engine.description}\n")
    if args.synthetisch:
        source = synthetic(corpus, args.anzahl, *map(int, args.teil.split("/")))
    else:
        source = microphone(corpus, settings["audio"]["device"])
    results = run(source, engine, judge, args.behalten)
    if not results:
        return 0
    text = summary(results, engine.description)
    print("\n" + text)
    report = args.bericht or cache_dir() / "sprachtest.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(text, encoding="utf-8")
    report.with_suffix(".json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nBericht: {report}")
    good = 100 * sum(r["problem"] is None for r in results) / len(results)
    return 0 if good >= args.mindestens else 1


if __name__ == "__main__":
    sys.exit(main())
