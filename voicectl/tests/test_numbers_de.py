import pytest

from voicectl.nlu.numbers_de import parse_integer, parse_number, replace_number_words

UNITS = ["", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun"]
TEENS = ["zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
TENS = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]


def spell(n: int) -> str:
    """Unabhängiger Gegenspieler zum Parser."""
    if n >= 1000:
        return spell_part(n // 1000) + "tausend" + (spell(n % 1000) if n % 1000 else "")
    if n >= 100:
        return UNITS[n // 100] + "hundert" + (spell(n % 100) if n % 100 else "")
    if n >= 20:
        return (UNITS[n % 10] + "und" if n % 10 else "") + TENS[n // 10]
    if n >= 10:
        return TEENS[n - 10]
    return "eins" if n == 1 else "null" if n == 0 else UNITS[n]


def spell_part(n: int) -> str:
    word = spell(n)
    return word[:-1] if word.endswith("eins") else word


@pytest.mark.parametrize("n", range(0, 1001))
def test_every_number_to_1000(n):
    assert parse_integer(spell(n)) == n


@pytest.mark.parametrize("n", [1001, 1999, 12345, 38009, 99999, 100000, 123456, 700007, 999999])
def test_large_numbers(n):
    assert parse_integer(spell(n)) == n


@pytest.mark.parametrize("n", range(1, 181))
def test_dialect_1_to_180(n):
    """Dieselbe Reihe wie bei der eigenen Aufnahme, in umgangssprachlicher Lautung."""
    word = spell(n)
    for standard, spoken in (("zig", "zich"), ("ßig", "ßich"), ("fünfz", "fuffz"), ("zwei", "zwo"),
                             ("undz", "unz"), ("undv", "unv"), ("hundert", "hunnert")):
        word = word.replace(standard, spoken)
    assert parse_integer(word) == n, word


@pytest.mark.parametrize("text,value", [
    ("einhundertdreiundzwanzig", 123), ("hundertdreiundzwanzig", 123), ("hundertundeins", 101),
    ("acht und dreißig", 38), ("Ein Hundert zwanzig", 120), ("dreissig", 30), ("fuenf", 5), ("zwölf", 12),
    ("neunzehnhundertachtzig", 1980), ("zweitausendsechsundzwanzig", 2026), ("eine Million", 10**6),
    ("zwei Millionen dreihunderttausend", 2_300_000), ("eine Milliarde", 10**9), ("zwo", 2),
])
def test_forms(text, value):
    assert parse_integer(text) == value


@pytest.mark.parametrize("text", ["zwanzigdrei", "fünfsechs", "hundertmillionenhundertmillionen", "", "und",
                                  "undzwanzig", "einund", "hallo", "zehntausendtausend", "nullnull"])
def test_nonsense_is_rejected(text):
    assert parse_integer(text) is None


@pytest.mark.parametrize("text,out", [
    ("drei komma fünf", "3,5"), ("drei komma eins vier", "3,14"), ("null komma null fünf", "0,05"),
    ("zwei komma fünfundzwanzig", "2,25"), ("fünf und sechs", "5 und 6"),
    ("zwanzig einundzwanzig", "20 21"), ("ich habe eine Katze", "ich habe eine Katze"),
])
def test_in_sentences(text, out):
    assert replace_number_words(text) == out


def test_parse_number():
    assert parse_number("12.") == 12
    assert parse_number("sieben") == 7
    assert parse_number("viele") is None
