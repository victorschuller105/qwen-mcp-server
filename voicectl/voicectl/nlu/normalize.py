"""Transkripte säubern: Vergleichsform, Füllwörter, Halluzinationen, Diktat-Satzzeichen."""

from __future__ import annotations

import re

FILLERS = {
    "bitte", "mal", "ma", "doch", "eben", "kurz", "jetzt", "nun", "halt", "so", "also", "mir",
    "dann", "danach", "okay", "hey", "ey", "äh", "ähm",
}

# Typische Whisper-Ausgaben bei Stille oder Musik (Trainingsdaten aus Untertiteln).
_HALLUCINATIONS = re.compile(
    r"untertitel|amara\.org|copyright (?:wdr|zdf|swr|ndr)|im auftrag des zdf|"
    r"vielen dank f[üu]rs? (?:zuschauen|zusehen|zuh[öo]ren)|bis zum n[äa]chsten mal|"
    r"abonniert? (?:den|meinen) kanal|^\W*(?:vielen dank|danke|tsch[üu]ss|musik|applaus)\W*$",
    re.IGNORECASE,
)


def is_hallucination(text: str) -> bool:
    if not re.search(r"\w", text) or _HALLUCINATIONS.search(text):
        return True
    words = re.findall(r"\w+", text.lower())
    # Endlosschleifen wie „ja ja ja ja ja ja ja“
    return len(words) >= 8 and len(set(words)) <= 2


def compact(text: str) -> str:
    """„Record Box“ und „recordbox“ werden gleich."""
    return re.sub(r"[\W_]+", "", text.lower())


def word_spans(text: str) -> list[tuple[str, int, int]]:
    """Wörter in Kleinschreibung samt Position im Original. „Rechne38“ sind zwei Wörter."""
    return [(m[0].lower(), m.start(), m.end()) for m in re.finditer(r"\d+|[^\W\d]+", text)]


_WS = r"[ \t]*"
_PUNCTUATION = [
    # (gesprochen, Zeichen, Leerzeichen davor, Leerzeichen danach)
    (r"neuer absatz", "\n\n", False, False),
    (r"neue zeile|zeilenumbruch", "\n", False, False),
    (r"fragezeichen", "?", False, True),
    (r"ausrufe?zeichen", "!", False, True),
    (r"doppelpunkt", ":", False, True),
    (r"semikolon|strichpunkt", ";", False, True),
    (r"gedankenstrich", "–", True, True),
    (r"bindestrich", "-", False, False),
    (r"schrägstrich", "/", False, False),
    (r"klammer auf", "(", True, False),
    (r"klammer zu", ")", False, True),
    (r"anführungszeichen auf", "„", True, False),
    (r"anführungszeichen zu", "“", False, True),
    (r"komma", ",", False, True),
    (r"punkt", ".", False, True),
]


def apply_spoken_punctuation(text: str) -> str:
    """Nur im Diktatmodus: „Hallo Komma neue Zeile“ → „Hallo,\\n“."""
    for spoken, char, before, after in _PUNCTUATION:
        # Von Whisper selbst gesetzte Zeichen rund um das Befehlswort mitnehmen.
        text = re.sub(
            rf"{_WS}[,.;:]?{_WS}(?<!\w)(?:{spoken})(?!\w)[,.;:!?]?{_WS}",
            lambda _m, c=char, b=before, a=after: (" " if b else "") + c + (" " if a else ""),
            text,
            flags=re.IGNORECASE,
        )
    text = re.sub(r"[ \t]+([,.;:!?)\n])", r"\1", text)
    text = re.sub(r"([.!?]\s+|\n)([a-zäöü])", lambda m: m[1] + m[2].upper(), text)
    return re.sub(r"[ \t]{2,}", " ", text).strip(" \t")


def clean_typed_text(text: str) -> str:
    """Text für „schreibe …“: Steuerzeichen raus, automatischer Schlusspunkt bei Kurztext weg."""
    text = "".join(c for c in text if c.isprintable()).strip()
    if len(text.split()) <= 3 and text.endswith(".") and not re.search(r"[.!?,:;]", text[:-1]):
        text = text[:-1]
    return text
