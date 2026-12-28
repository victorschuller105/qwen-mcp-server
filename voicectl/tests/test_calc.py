import time

import pytest

from voicectl.actions.calc import CalcError, calculate, is_expression


@pytest.mark.parametrize("text,plain", [
    ("38-9", "29"), ("38 minus 9.", "29"), ("achtunddreißig minus neun", "29"), ("38 – 9 =", "29"),
    ("drei komma fünf mal zwei", "7"), ("1.234,56 + 1", "1235,56"), ("3.5*2", "7"), ("1.500 mal 2", "3000"),
    ("10 geteilt durch 4", "2,5"), ("10:4", "2,5"), ("3x4", "12"), ("mal 3 mal 4", "12"), ("3 ma 4", "12"),
    ("klammer auf 3 plus 4 klammer zu mal 2", "14"), ("2 plus 3 mal 4", "14"), ("10 minus 3 minus 2", "5"),
    ("15 Prozent von 80", "12"), ("19 % von 100", "19"), ("100 plus 19 Prozent", "119"),
    ("119 minus 19 Prozent", "96,39"), ("50 Prozent", "0,5"), ("200 mal 10 prozent", "20"),
    ("2 hoch 10", "1024"), ("2 hoch 3 hoch 2", "512"), ("-2^2", "-4"), ("zwei hoch minus eins", "0,5"),
    ("5 zum Quadrat", "25"), ("wurzel aus 16", "4"), ("die Quadratwurzel aus 16 plus 9", "13"),
    ("0,1 + 0,2", "0,3"), ("minus 5 plus 3", "-2"), ("38 Euro minus 9 Euro", "29"), ("38€-9€", "29"),
    ("5 Millionen durch 4", "1250000"), ("hundert zwanzig plus eins", "121"), ("1/3", "0,3333333333"),
    ("fuffzich plus zwoundzwanzich", "72"), ("(3+4)*2", "14"), ("((3+4", "7"), ("5 minus 5", "0"),
])
def test_values(text, plain):
    assert calculate(text).plain == plain


def test_display():
    r = calculate("1000 mal 1234,5")
    assert str(r) == "1000 × 1234,5 = 1.234.500"
    assert str(calculate("38-9")) == "38 − 9 = 29"
    assert str(calculate("1/3")).count("≈") == 1


@pytest.mark.parametrize("text", [
    "", "hallo", "1/0", "1 durch (2-2)", "drei vier", "2 hoch", "0 hoch 0", "9^9^9", "10^70", "2^-2000",
    "wurzel aus -4", "(-8)^0,5", "__import__('os')", "1;2", "1,2,3", "(" * 60 + "1", "1+" * 150, "3 + + * 4",
    "2" + "^2" * 60,
])
def test_errors_are_friendly(text):
    with pytest.raises(CalcError) as e:
        calculate(text)
    assert str(e.value)


def test_cannot_hang():
    start = time.perf_counter()
    for text in ("999^999", "9^999^1", "1,0000001^1000", "999999999999^3"):
        try:
            calculate(text)
        except CalcError:
            pass
    assert time.perf_counter() - start < 1


def test_is_expression():
    assert is_expression("38 minus 9")
    assert not is_expression("die Hauptstadt von Frankreich")
    assert not is_expression("5")
