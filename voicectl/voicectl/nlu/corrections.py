"""Persönliche Hörfehler ausgleichen, gelernt aus einer eigenen Aufnahme (siehe calibrate.py).

Gilt nur für Zahlen und Rechnungen, nie für geschriebenen Text oder App-Namen.
"""

from __future__ import annotations

import re


def apply_corrections(text: str, corrections: dict[str, str]) -> str:
    for heard in sorted(corrections, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(heard)}(?!\w)", corrections[heard], text, flags=re.IGNORECASE)
    return text
