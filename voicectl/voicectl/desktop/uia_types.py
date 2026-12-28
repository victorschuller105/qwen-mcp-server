"""Datentyp für UIA-Elemente, ohne Windows-Abhängigkeit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Element:
    name: str
    rect: tuple[int, int, int, int]
    raw: Any = None

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2
