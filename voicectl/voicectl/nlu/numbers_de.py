"""Deutsche Zahlwörter in Zahlen umwandeln.

Kompositorisch statt Wörterbuch: „achtunddreißig“, „acht und dreißig“ und
„einhundertdreiundzwanzig“ laufen durch dieselbe kleine Grammatik. Ungültige
Verbindungen („zwanzigdrei“, „fünfsechs“) ergeben None statt einer geratenen Zahl.
"""

from __future__ import annotations

import re

_UNITS = {
    "ein": 1, "eins": 1, "eine": 1, "einen": 1, "einem": 1, "einer": 1,
    "zwei": 2, "zwo": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6,
    "sieben": 7, "acht": 8, "neun": 9,
}
_TEENS = {
    "zehn": 10, "elf": 11, "zwölf": 12, "dreizehn": 13, "vierzehn": 14,
    "fünfzehn": 15, "sechzehn": 16, "siebzehn": 17, "achtzehn": 18, "neunzehn": 19,
}
_TENS = {
    "zwanzig": 20, "dreißig": 30, "vierzig": 40, "fünfzig": 50,
    "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90,
}
_BIG = [
    (re.compile(r"milliarden?"), 10**9),
    (re.compile(r"millionen|million"), 10**6),
]
_MAX_TOKENS = 14

# Einzelwörter, die ein Zahlwort beginnen dürfen. „eine“ usw. zählt nur mit Skala
# („eine Million“), sonst würde „eine“ in normalen Sätzen zur Zahl.
_ARTICLES = {"ein", "eine", "einen", "einem", "einer"}


_UNIT = r"(?:ein|zwei|zwo|drei|vier|fünf|sechs|sieben|acht|neun)"
_TEN = r"(?:zwanzig|dreißig|vierzig|fünfzig|sechzig|siebzig|achtzig|neunzig)"
# Umgangssprache, Dialekt und typische Schreibweisen der Spracherkennung
_VARIANTS = [
    (re.compile(p), r)
    for p, r in (
        (r"dreiss(?=i)", "dreiß"), (r"zwoelf", "zwölf"),
        (r"fuenf|fümf|fünef|fuffz(?=ig|ich|ehn)|fuchz(?=ig|ich|ehn)|funfz(?=ig|ich|ehn)",
         lambda m: "fünfz" if m[0].endswith("z") else "fünf"),
        (r"(?<=[zß])(?:ich|isch|sch|g)(?![a-zäöüß])", "ig"),  # zwanzich, zwanzisch, zwanzsch
        (r"sechsz(?=ig|ehn)", "sechz"), (r"siebenz(?=ig|ehn)", "siebz"), (r"sibz", "siebz"),
        (r"hunnert|hundat|hundad", "hundert"), (r"tausnd|dausend", "tausend"),
        (r"einsund", "einund"),
        (rf"({_UNIT})(?:un|en|n|nt|unt)({_TEN})", r"\1und\2"),  # fünfunzwanzig
        (r"^(vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf)e$", r"\1"),  # fünfe, neune
    )
]


def fold(word: str) -> str:
    """Schreib- und Aussprachevarianten auf Hochdeutsch bringen (fuffzich → fünfzig)."""
    w = word.lower()
    for pattern, replacement in _VARIANTS:
        w = pattern.sub(replacement, w)
    return w


def _below_100(s: str) -> int | None:
    for table in (_UNITS, _TEENS, _TENS):
        if s in table:
            return table[s]
    for tens, value in _TENS.items():
        if s.endswith("und" + tens):
            unit = _UNITS.get(s[: -len("und" + tens)])
            return value + unit if unit else None
    return None


def _split_scale(s: str, word: str, scale: int, head_fn, tail_fn, head_max: int) -> int | None:
    head, tail = s.split(word, 1)
    h = 1 if not head else head_fn(head)
    if h is None or not 1 <= h <= head_max:
        return None
    if not tail:
        return h * scale
    t = tail_fn(tail)
    if t is None and tail.startswith("und"):
        t = tail_fn(tail[3:])
    return h * scale + t if t else None


def _below_1000(s: str) -> int | None:
    if "hundert" in s:
        # Bis 19, damit „neunzehnhundertachtzig“ funktioniert.
        return _split_scale(s, "hundert", 100, _below_100, _below_100, 19)
    return _below_100(s)


def _below_million(s: str) -> int | None:
    if "tausend" in s:
        return _split_scale(s, "tausend", 1000, _below_1000, _below_1000, 999)
    return _below_1000(s)


def parse_integer(text: str) -> int | None:
    """Ein zusammengeschriebenes oder getrenntes ganzes Zahlwort, sonst None."""
    s = re.sub(r"[\s-]+", "", fold(text))
    if not s:
        return None
    if s == "null":
        return 0
    total, last_scale = 0, None
    for pattern, scale in _BIG:
        m = pattern.search(s)
        if not m:
            continue
        head = s[: m.start()]
        h = 1 if not head else _below_million(head)
        if h is None or h > 999:
            return None
        total += h * scale
        last_scale = scale
        s = s[m.end():]
        if s.startswith("und") and s != "und":
            s = s[3:]
    if not s:
        return total if last_scale else None
    rest = _below_million(s)
    return None if rest is None else total + rest


def _is_number_part(word: str) -> bool:
    w = fold(word)
    return w == "und" or bool(
        re.fullmatch(
            r"(?:null|ein(?:s|e|en|em|er)?|zwei|zwo|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|"
            r"zwölf|zwan|sech|sieb|zig|ßig|hundert|tausend|million(?:en)?|milliarden?|und)+",
            w,
        )
    )



def replace_number_words(text: str) -> str:
    """Alle Zahlwörter im Text durch Ziffern ersetzen („drei komma fünf“ → „3,5“)."""
    tokens = re.findall(r"\w+|[^\w\s]", text)
    out: list[str] = []
    i = 0
    while i < len(tokens):
        value, used = _longest_number(tokens, i)
        if value is None:
            out.append(tokens[i])
            i += 1
            continue
        i += used
        number = str(value)
        if i + 1 < len(tokens) and tokens[i].lower() == "komma":
            decimals, j = "", i + 1
            while j < len(tokens):
                if tokens[j].isdigit():
                    decimals += tokens[j]
                    j += 1
                    continue
                # „komma fünfundzwanzig“ ist eine Zahl, „komma zwei fünf“ sind Ziffern.
                n, k = _longest_number(tokens, j)
                if n is None or n >= 100:
                    break
                decimals += str(n)
                j += k
            if decimals:
                number += "," + decimals
                i = j
        out.append(number)
    return " ".join(out)


def _longest_number(tokens: list[str], start: int) -> tuple[int | None, int]:
    end = start
    while (
        end < len(tokens)
        and end - start < _MAX_TOKENS
        and _is_number_part(tokens[end])
    ):
        end += 1
    for stop in range(end, start, -1):
        words = tokens[start:stop]
        if fold(words[0]) == "und" or fold(words[-1]) == "und":
            continue
        if len(words) == 1 and fold(words[0]) in _ARTICLES - {"ein"}:
            continue
        value = parse_integer("".join(words))
        if value is not None:
            return value, stop - start
    return None, 0


def parse_number(text: str) -> int | None:
    """Ganze Zahl aus Ziffern oder Wörtern, z. B. für „klick sieben“."""
    t = text.strip(" .,!?%").lower()
    if t.isdecimal() and len(t) < 10:
        return int(t)
    return parse_integer(t)
