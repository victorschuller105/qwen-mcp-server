"""Eigene Aussprache prüfen und lernen: eine Aufnahme, in der man Zahlen der Reihe nach aufsagt.

    voicectl-cli --kalibrieren zahlen.m4a --von 1 --bis 180 [--speichern]

Die Aufnahme wird an Sprechpausen zerlegt, erkannt und mit der erwarteten Reihe abgeglichen.
Gelernt werden nur Hörfehler, die selbst keine Zahl und kein Befehlswort sind. Verwechslungen
zwischen zwei echten Zahlen (16 statt 60) lassen sich so nicht beheben und werden nur gemeldet.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .audio.capture import load_file
from .audio.vad import FRAME, RATE, speech_probabilities
from .config import load_commands, load_settings, save_corrections
from .desktop import ActionError
from .nlu.normalize import FILLERS
from .nlu.numbers_de import replace_number_words

_PROTECTED = FILLERS | {
    "plus", "minus", "mal", "durch", "geteilt", "hoch", "prozent", "komma", "punkt", "klammer", "wurzel",
    "von", "aus", "auf", "zu", "und", "ist", "euro", "x",
}


@dataclass(frozen=True)
class Heard:
    text: str
    number: int | None


def segments(audio: np.ndarray, pause_ms: int = 220, pad_ms: int = 150) -> list[np.ndarray]:
    """An Sprechpausen teilen. pad_ms Rand bleibt stehen, damit Anlaute nicht fehlen."""
    voiced = np.flatnonzero(speech_probabilities(audio) > 0.5)
    if not len(voiced):
        return []
    gap = pause_ms * RATE // 1000 // FRAME
    breaks = np.flatnonzero(np.diff(voiced) > gap)
    starts = [voiced[0], *voiced[breaks + 1]]
    ends = [*voiced[breaks], voiced[-1]]
    pad = pad_ms * RATE // 1000
    return [audio[max(0, a * FRAME - pad): (b + 1) * FRAME + pad] for a, b in zip(starts, ends, strict=True)]


def parse_heard(transcript: str) -> list[Heard]:
    """„Elf, zwölf, Dreizen“ → 11, 12, unbekannt „dreizen“."""
    out: list[Heard] = []
    # Kommas trennen beim Aufzählen Zahlen und sind hier nie Dezimalkommas.
    for part in re.split(r"[,.;:!?\n]+", transcript.lower()):
        unknown: list[str] = []
        for token in replace_number_words(part).split():
            if token.isdecimal():
                if unknown:
                    out.append(Heard(" ".join(unknown), None))
                    unknown = []
                out.append(Heard(token, int(token)))
            else:
                unknown.append(token)
        if unknown:
            out.append(Heard(" ".join(unknown), None))
    return out


def align(expected: list[int], heard: list[Heard]) -> list[tuple[int | None, Heard | None]]:
    """Beide Reihen mit den wenigsten Abweichungen übereinanderlegen (Editierdistanz)."""
    n, m = len(expected), len(heard)
    cost = np.zeros((n + 1, m + 1))
    cost[:, 0], cost[0, :] = np.arange(n + 1), np.arange(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            swap = 0 if heard[j - 1].number == expected[i - 1] else 1
            cost[i, j] = min(cost[i - 1, j - 1] + swap, cost[i - 1, j] + 1, cost[i, j - 1] + 1)
    pairs, i, j = [], n, m
    while i or j:
        if i and j:
            swap = 0 if heard[j - 1].number == expected[i - 1] else 1
            if cost[i, j] == cost[i - 1, j - 1] + swap:
                pairs.append((expected[i - 1], heard[j - 1]))
                i, j = i - 1, j - 1
                continue
        if i and cost[i, j] == cost[i - 1, j] + 1:
            pairs.append((expected[i - 1], None))
            i -= 1
        else:
            pairs.append((None, heard[j - 1]))
            j -= 1
    return pairs[::-1]


def learnable(pairs, protected: set[str] = frozenset()) -> dict[str, str]:
    """Eindeutige Hörfehler, die man gefahrlos ersetzen kann.

    Zählt nur, wenn die Nachbarn stimmen. Sonst ist unklar, welche Zahl gemeint war.
    """
    right = [e is not None and h is not None and h.number == e for e, h in pairs]
    found: dict[str, set[int]] = defaultdict(set)
    for k, (number, heard) in enumerate(pairs):
        if number is None or heard is None or heard.number is not None:
            continue
        if (k > 0 and not right[k - 1]) or (k + 1 < len(pairs) and not right[k + 1]):
            continue
        found[heard.text].add(number)
    out = {}
    for text, numbers in found.items():
        parts = text.split()
        if len(numbers) == 1 and len(text) >= 3 and len(parts) <= 3 and not set(parts) & (_PROTECTED | protected):
            out[text] = str(next(iter(numbers)))
    return out


def report(pairs, corrections: dict[str, str]) -> str:
    total = sum(e is not None for e, _ in pairs)
    good = sum(e is not None and h is not None and h.number == e for e, h in pairs)
    lines = [f"Richtig verstanden: {good} von {total} ({100 * good / max(total, 1):.0f} %)"]
    for e, h in pairs:
        if e is None:
            lines.append(f"  zusätzlich gehört: „{h.text}“")
        elif h is None:
            lines.append(f"  {e}: nicht gehört")
        elif h.number != e:
            learned = "  → lernbar" if h.text in corrections else ""
            lines.append(f"  {e}: verstanden als „{h.text}“{learned}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kalibrieren", description=__doc__.split("\n")[0])
    parser.add_argument("datei", type=Path, help="Aufnahme (wav, mp3, m4a, ogg …)")
    parser.add_argument("--von", type=int, default=1)
    parser.add_argument("--bis", type=int, default=180)
    parser.add_argument("--modell", help="Whisper-Modell, sonst das aus den Einstellungen")
    parser.add_argument("--speichern", action="store_true", help="gelernte Korrekturen übernehmen")
    args = parser.parse_args(argv)
    if not args.datei.is_file():
        parser.error(f"Datei nicht gefunden: {args.datei}")
    if not 0 <= args.von <= args.bis <= 10000:
        parser.error("--von und --bis passen nicht zusammen")

    from .asr import create_engine

    try:
        parts = segments(load_file(args.datei))
    except ActionError as e:
        parser.error(str(e))
    if not parts:
        print("In der Aufnahme ist keine Sprache zu hören.")
        return 1

    settings, commands = load_settings(), load_commands()
    if args.modell:
        settings["asr"]["model"] = args.modell
    engine = create_engine(settings["asr"], [], print)
    print(f"{len(parts)} Abschnitte, Erkennung: {engine.description}")
    heard: list[Heard] = []
    for part in parts:
        heard += parse_heard(engine.transcribe(part))
    pairs = align(list(range(args.von, args.bis + 1)), heard)
    protected = {
        w for c in commands["commands"] for p in c["patterns"] for w in re.findall(r"\w+", p.lower())
    }
    corrections = learnable(pairs, protected)
    print(report(pairs, corrections))
    if corrections and args.speichern:
        print(f"\n{len(corrections)} Korrekturen gespeichert in {save_corrections(corrections)}")
        print("Bitte voicectl neu starten.")
    elif corrections:
        print(f"\n{len(corrections)} Hörfehler sind lernbar. Mit --speichern übernehmen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
