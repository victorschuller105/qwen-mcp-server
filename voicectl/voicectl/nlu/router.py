"""Regel-Router: Transkript → Intent. Deterministisch, ohne Netz, wenige Millisekunden.

Muster bestehen aus festen Wörtern und höchstens zwei Platzhaltern. Feste Wörter ab fünf
Buchstaben dürfen leicht abweichen („Öffner Chrome“), exakte Treffer gewinnen immer.
Freitext wird unverändert aus dem Original übernommen, inklusive Großschreibung.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from ..actions.calc import is_expression
from ..policy.guard import effective_risk
from .corrections import apply_corrections
from .normalize import FILLERS, word_spans
from .numbers_de import parse_number

_MIN_FUZZY_LEN = 5
_WORD_THRESHOLD = 83
_PHRASE_THRESHOLD = 88
# In diesen Platzhaltern sind „mal“ und „bitte“ Inhalt, kein Füllwort.
_VERBATIM = {"text", "expr"}
_UMLAUTS = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})


@dataclass
class Match:
    intent: str
    slots: dict[str, Any] = field(default_factory=dict)
    risk: int = 0
    score: float = 100.0
    source: str = "regel"


@dataclass(frozen=True)
class _Pattern:
    parts: tuple[str, ...]  # „{app}“ oder Wort
    intent: str
    args: tuple[tuple[str, Any], ...]
    risk: int

    @property
    def literals(self) -> int:
        return sum(not p.startswith("{") for p in self.parts)


class Router:
    def __init__(self, commands: list[dict[str, Any]], corrections: dict[str, str] | None = None):
        self.corrections = corrections or {}
        self.patterns: list[_Pattern] = []
        for c in commands:
            for text in c["patterns"]:
                parts = tuple(re.findall(r"\{\w+\}|\w+", text.lower()))
                if not parts or parts[0].startswith("{"):
                    raise ValueError(f"Muster braucht ein festes Wort am Anfang: {text!r}")
                self.patterns.append(
                    _Pattern(parts, c["intent"], tuple((c.get("args") or {}).items()), int(c.get("risk", 0)))
                )

    def route(self, transcript: str) -> Match | None:
        text = transcript.strip()
        words = word_spans(text)
        while words and words[0][0] in FILLERS:
            words = words[1:]
        if not words:
            return None

        best: tuple[tuple, Match] | None = None
        for order, p in enumerate(self.patterns):
            found = self._match(p, words, text)
            if found is None:
                continue
            slots, score = found
            # exakt vor unscharf, mehr feste Wörter vor weniger, sonst Reihenfolge der Datei
            key = (score == 100, p.literals, score, -order)
            if best is None or key > best[0]:
                best = key, Match(p.intent, {**slots, **dict(p.args)}, p.risk, score)
        return best[1] if best else self._similar_phrase(words) or self._bare_expression(words, text)

    def _bare_expression(self, words, text) -> Match | None:
        """„38 minus 9“ ohne „rechne“, oder mit verhörtem Anfang („Watt is 30 minus 11“)."""
        for word, start, _ in words[:3]:
            expr = apply_corrections(text[start:], self.corrections)
            if is_expression(expr):
                return Match("calculate", {"expr": expr}, 0, 90.0)
            if word.isdigit():
                break
        return None

    def _similar_phrase(self, words) -> Match | None:
        """„Zroll nach unten“: feste Sätze als Ganzes vergleichen. Nie für kritische Befehle."""
        said = "".join(w for w, _, _ in words if w not in FILLERS)
        best, best_score = None, _PHRASE_THRESHOLD
        for p in self.patterns:
            phrase = "".join(p.parts)
            if "{" in phrase or len(phrase) < 7 or p.intent == "confirm" or effective_risk(p.intent, p.risk) >= 2:
                continue
            score = fuzz.ratio(said, phrase)
            if score >= best_score:
                best, best_score = p, score
        return Match(best.intent, dict(best.args), best.risk, min(best_score, 98.0)) if best else None

    def _match(self, p: _Pattern, words, text) -> tuple[dict[str, Any], float] | None:
        i, scores, slots = 0, [], {}
        parts = p.parts
        for k, part in enumerate(parts):
            if not part.startswith("{"):
                while i < len(words) and words[i][0] in FILLERS and words[i][0] != part:
                    i += 1
                if i >= len(words):
                    return None
                score = _word_score(part, words[i][0])
                if score is None:
                    return None
                scores.append(score)
                i += 1
                continue
            name = part[1:-1]
            end = len(words)
            if k + 1 < len(parts):  # bis zum nächsten festen Wort
                following = parts[k + 1]
                end = next(
                    (j for j in range(i + 1, len(words)) if _word_score(following, words[j][0])), None
                )
                if end is None:
                    return None
            value = _slot(name, words[i:end], text, k + 1 == len(parts), self.corrections)
            if value is None:
                return None
            slots[name] = value
            i = end
        while i < len(words) and words[i][0] in FILLERS:
            i += 1
        if i < len(words):
            return None
        if dict(p.args).get("only_if_expression") and not is_expression(slots["expr"]):
            return None
        return slots, min(scores)


def _word_score(expected: str, actual: str) -> float | None:
    if expected == actual:
        return 100.0
    expected, actual = expected.translate(_UMLAUTS), actual.translate(_UMLAUTS)
    if expected == actual:
        return 99.0
    if min(len(expected), len(actual)) < _MIN_FUZZY_LEN:
        return None
    score = fuzz.ratio(expected, actual)
    return min(score, 99.0) if score >= _WORD_THRESHOLD else None


def _slot(name: str, words, text: str, last: bool, corrections: dict[str, str]):
    if name not in _VERBATIM:
        while words and words[0][0] in FILLERS:
            words = words[1:]
        while words and words[-1][0] in FILLERS:
            words = words[:-1]
    if not words:
        return None
    start, end = words[0][1], words[-1][2]
    if name in _VERBATIM:
        # Zeichen direkt vor dem ersten Wort gehören dazu („-5“, „(3+4)“, „„Hallo““).
        while start > 0 and text[start - 1] in "-−(„\"'+√#@/.":
            start -= 1
        value = text[start:].strip() if last else text[start:end]
        return apply_corrections(value, corrections) if name == "expr" else value
    value = text[start:end]
    if name == "num":
        return parse_number(apply_corrections(value, corrections))
    if name == "app":
        value = re.sub(r"^(?:den|die|das|der|dem)\s+", "", value, flags=re.IGNORECASE)
    return value
