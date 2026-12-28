"""Sicherer Rechner für gesprochene deutsche Ausdrücke. Kein eval.

Text → Normalisierung → Tokens → rekursiver Abstieg → Decimal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import (
    ROUND_HALF_UP,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

from ..nlu.numbers_de import replace_number_words

MAX_INPUT = 200
MAX_DEPTH = 40
MAX_EXPONENT = 1000
MAX_DIGITS = 60
SHOWN_DECIMALS = 10


class CalcError(ValueError):
    """Fehler mit einer Meldung, die man dem Nutzer zeigen kann."""


@dataclass(frozen=True)
class CalcResult:
    expression: str  # „38 − 9“
    value: Decimal
    display: str  # „1.234,5“
    plain: str  # „1234,5“ für die Zwischenablage
    exact: bool

    def __str__(self) -> str:
        return f"{self.expression} {'=' if self.exact else '≈'} {self.display}"


# Reihenfolge zählt: längere Wendungen zuerst.
_WORDS = [
    (r"klammer auf", "("),
    (r"klammer zu", ")"),
    (r"(?:ge|je)teilt (?:durch|dursch)|dividiert durch", "/"),
    (r"multipliziert mit", "*"),
    (r"(?:die )?(?:quadrat)?wurzel (?:aus|von)", "√"),
    (r"zum quadrat|im quadrat|quadriert", "^2"),
    (r"hoch", "^"),
    (r"prozent von|% von", "% *"),
    (r"prozent", "%"),
    (r"plus", "+"),
    (r"minus|weniger", "-"),
    (r"mal|ma|x", "*"),
    (r"durch|dursch", "/"),
    (r"euro", " "),
]
_NOISE_START = re.compile(r"^(?:(?:mal|ma|bitte|doch|eben|kurz|halt|so|was|wie viel|wieviel|ist|sind)\s+)+")
_NOISE_END = re.compile(r"(?:\s+(?:bitte|ist gleich|gleich|ergibt|aus))+$")
_NUMBER = re.compile(r"\d+(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?")


def normalize_expression(text: str) -> str:
    """Gesprochene Formulierung in reine Rechenzeichen übersetzen."""
    s = text.lower().strip()
    for chars, repl in (("−–—", "-"), ("×·∙✕", "*"), ("÷:", "/"), ("€", " "), ("²", "^2"), ("³", "^3")):
        for c in chars:
            s = s.replace(c, repl)
    # „38-9.“, „38 minus 9?“, „38-9 =“ – aber „3.5“ bleibt.
    s = re.sub(r"[?!=;\"„“”]", " ", s)
    s = re.sub(r"[.,](?=\s|$)", " ", s).strip()
    s = _NOISE_END.sub("", _NOISE_START.sub("", s))
    s = re.sub(r"(?<=\d)er(?!\w)", "", s)  # „77 plus 16er“
    # 3x4 / 3 x 4
    s = re.sub(r"(?<=\d)\s*x\s*(?=\d)", "*", s)
    # Operatorwörter vor den Zahlwörtern ersetzen, „komma“ gehört zur Zahl.
    for pattern, repl in _WORDS:
        s = re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", f" {repl} ", s)
    # Ziffern mit Dezimaltrennern vor der Wort-Tokenisierung schützen.
    parts = re.split(r"(\d[\d.,]*)", s)
    s = " ".join(p if re.match(r"\d", p) else replace_number_words(p) for p in parts)
    s = re.sub(r"(\d+)\s+komma\s+((?:\d\s*)+)", lambda m: m[1] + "," + m[2].replace(" ", "") + " ", s)
    # „5 Millionen“ ist jetzt „5 1000000“ und wird zu „(5*1000000)“
    s = re.sub(r"(\d[\d.,]*)\s+(1000|1000000|1000000000)(?![\d.,])", r"(\1*\2)", s)
    return re.sub(r"\s+", " ", s).strip()


def _to_decimal(token: str) -> Decimal:
    if re.fullmatch(r"\d+(?:\.\d{3})+(?:,\d+)?", token):
        token = token.replace(".", "")  # deutsche Tausenderpunkte
    return Decimal(token.replace(",", "."))


def _tokenize(s: str) -> list[str]:
    tokens, i = [], 0
    while i < len(s):
        if s[i].isspace():
            i += 1
            continue
        m = _NUMBER.match(s, i)
        if m:
            tokens.append(m[0])
            i = m.end()
        elif s[i] in "+-*/^%()√":
            tokens.append(s[i])
            i += 1
        else:
            word = re.match(r"\w+|.", s[i:])[0]
            raise CalcError(f"„{word}“ verstehe ich nicht als Rechnung")
    return tokens


class _Parser:
    """summe → produkt → vorzeichen → potenz → postfix → atom"""

    def __init__(self, tokens: list[str]):
        self.tokens, self.pos, self.depth = tokens, 0, 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self) -> str:
        t = self.peek()
        if t is None:
            raise CalcError("Die Rechnung ist unvollständig")
        self.pos += 1
        return t

    def parse(self) -> Decimal:
        value = self.sum()
        if self.peek() is not None:
            raise CalcError(f"Zwischen den Zahlen fehlt ein Rechenzeichen (bei „{self.peek()}“)")
        return value

    def sum(self) -> Decimal:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise CalcError("Zu viele Klammern")
        value = self.product()[0]
        while self.peek() in ("+", "-"):
            op = self.take()
            right, is_percent = self.product()
            if is_percent:  # „100 plus 19 Prozent“ = 119, wie auf dem Taschenrechner
                right = value * right
            value = value + right if op == "+" else value - right
        self.depth -= 1
        return value

    def product(self) -> tuple[Decimal, bool]:
        value, is_percent = self.signed()
        while self.peek() in ("*", "/"):
            op = self.take()
            right = self.signed()[0]
            if op == "/" and right == 0:
                raise CalcError("Durch null kann man nicht teilen")
            value = value * right if op == "*" else value / right
            is_percent = False
        return value, is_percent

    def signed(self) -> tuple[Decimal, bool]:
        sign = 1
        while self.peek() in ("+", "-"):
            sign = -sign if self.take() == "-" else sign
        value, is_percent = self.power()
        return sign * value, is_percent

    def power(self) -> tuple[Decimal, bool]:
        base = self.atom()
        if self.peek() == "^":
            self.take()
            negative = False
            while self.peek() in ("+", "-"):
                negative ^= self.take() == "-"
            self.depth += 1
            if self.depth > MAX_DEPTH:
                raise CalcError("Zu viele Potenzen")
            exponent = self.power()[0]
            self.depth -= 1
            base = _power(base, -exponent if negative else exponent)
        is_percent = False
        while self.peek() == "%":
            self.take()
            base, is_percent = base / 100, True
        return base, is_percent

    def atom(self) -> Decimal:
        t = self.take()
        if t == "(":
            value = self.sum()
            if self.peek() is not None:  # fehlende letzte Klammer verzeihen
                if self.take() != ")":
                    raise CalcError("Eine Klammer wurde nicht geschlossen")
            return value
        if t == "√":
            value = self.atom()
            if value < 0:
                raise CalcError("Aus negativen Zahlen kann ich keine Wurzel ziehen")
            return value.sqrt()
        if t[0].isdigit():
            return _to_decimal(t)
        raise CalcError("Die Rechnung ist unvollständig")


def _power(base: Decimal, exponent: Decimal) -> Decimal:
    if abs(exponent) > MAX_EXPONENT:
        raise CalcError("Die Hochzahl ist zu groß")
    if base == 0 and exponent <= 0:
        raise CalcError("Null hoch null oder hoch minus ist nicht definiert")
    if base < 0 and exponent != exponent.to_integral_value():
        raise CalcError("Das Ergebnis ist keine reelle Zahl")
    return base**exponent


def _format(value: Decimal) -> tuple[str, str, bool]:
    if value and abs(value) < Decimal(10) ** -SHOWN_DECIMALS:
        text = f"{value:.6E}".replace(".", ",")
        return text, text, False
    rounded = value.quantize(Decimal(1).scaleb(-SHOWN_DECIMALS), rounding=ROUND_HALF_UP)
    text = f"{rounded:f}".rstrip("0").rstrip(".")
    if text in ("-0", ""):
        text = "0"
    whole, _, frac = text.partition(".")
    sign, digits = ("−", whole[1:]) if whole.startswith("-") else ("", whole)
    display = sign + re.sub(r"(?<=\d)(?=(\d{3})+$)", ".", digits) + ("," + frac if frac else "")
    return display, whole + ("," + frac if frac else ""), rounded == value


def _pretty(tokens: list[str]) -> str:
    symbols = {"-": "−", "*": "×", "/": "÷"}
    out = ""
    prev = None
    for t in tokens:
        unary = t in "+-" and (prev is None or prev in "+-*/^(")
        if t in "+-*/" and not unary:
            out += f" {symbols.get(t, t)} "
        else:
            out += symbols.get(t, t)
        prev = t
    return out + ")" * (tokens.count("(") - tokens.count(")"))


def calculate(text: str) -> CalcResult:
    if len(text) > MAX_INPUT:
        raise CalcError("Die Rechnung ist zu lang")
    tokens = _tokenize(normalize_expression(text))
    if not any(t[0].isdigit() for t in tokens):
        raise CalcError("Ich habe keine Zahlen verstanden")
    context = Context(prec=MAX_DIGITS + SHOWN_DECIMALS + 5, Emax=5000, Emin=-5000)
    context.traps[DivisionByZero] = context.traps[InvalidOperation] = context.traps[Overflow] = True
    try:
        with localcontext(context):
            value = _Parser(tokens).parse()
            if value and value.adjusted() >= MAX_DIGITS:
                raise CalcError("Das Ergebnis ist zu groß")
            display, plain, exact = _format(value)
    except (DivisionByZero, InvalidOperation, Overflow) as e:
        raise CalcError("Das lässt sich nicht berechnen") from e
    return CalcResult(_pretty(tokens), value, display, plain, exact)


def is_expression(text: str) -> bool:
    """Für „was ist …“: nur echte Rechnungen, keine Wissensfragen."""
    try:
        tokens = _tokenize(normalize_expression(text))
    except CalcError:
        return False
    return any(t[0].isdigit() for t in tokens) and any(t in "+-*/^%√" for t in tokens)
