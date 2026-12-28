"""Klicken per Nummer: UIA-Elemente nummerieren, sonst 3×3-Raster zum Verfeinern."""

from __future__ import annotations

import logging
import time

from ..desktop import ActionError, NeedsConfirmation
from ..policy.guard import Guard, Verdict, Window

log = logging.getLogger(__name__)
VISIBLE_S = 30
Rect = tuple[int, int, int, int]


def cell(rect: Rect, number: int) -> Rect:
    """Feld 1–9 eines Rasters, zeilenweise von oben links."""
    if not 1 <= number <= 9:
        raise ActionError("Das Raster hat die Felder 1 bis 9")
    left, top, right, bottom = rect
    row, col = divmod(number - 1, 3)
    width, height = right - left, bottom - top
    return (left + width * col // 3, top + height * row // 3,
            left + width * (col + 1) // 3, top + height * (row + 1) // 3)


class ClickOverlay:
    def __init__(self, desktop, ui, uia=None, clock=time.monotonic):
        self.desktop, self.ui, self.clock = desktop, ui, clock
        self._uia = uia
        self.elements: list = []
        self.region: Rect | None = None
        self.window = Window()
        self.expires = 0.0

    @property
    def uia(self):
        if self._uia is None:
            from ..desktop import uia

            self._uia = uia
        return self._uia

    def _open(self, window: Window) -> Rect:
        if not window.handle:
            raise ActionError("Es ist kein Fenster aktiv")
        self.hide()
        self.window, self.expires = window, self.clock() + VISIBLE_S
        return self.desktop.rect(window.handle)

    def show_numbers(self, window: Window) -> str | None:
        rect = self._open(window)
        try:
            self.elements = self.uia.clickable_elements(window.handle, rect)
        except Exception:
            log.warning("UIA-Abfrage fehlgeschlagen", exc_info=True)
        if not self.elements:
            self.show_grid(window)
            return "Dieses Programm verrät seine Schaltflächen nicht, hier ist das Raster"
        labels = [(e.rect[0], e.rect[1], str(i)) for i, e in enumerate(self.elements, 1)]
        self.ui.show_labels(labels, VISIBLE_S)
        return None

    def show_grid(self, window: Window) -> None:
        self.region = self._open(window)
        self.ui.show_grid(self.region, VISIBLE_S)

    def hide(self) -> None:
        self.elements, self.region = [], None
        self.ui.hide_overlay()

    def refine(self, number: int, window: Window) -> None:
        self._check(window)
        if self.region is None:
            raise ActionError("Sag zuerst „zeige Raster“")
        region = cell(self.region, number)
        if region[2] - region[0] >= 9 and region[3] - region[1] >= 9:
            self.region = region
        self.expires = self.clock() + VISIBLE_S
        self.ui.show_grid(self.region, VISIBLE_S)

    def _check(self, window: Window) -> None:
        if not self.elements and self.region is None:
            raise ActionError("Sag zuerst „zeige Nummern“ oder „zeige Raster“")
        if self.clock() > self.expires or window.handle != self.window.handle:
            self.hide()
            raise ActionError("Die Nummern sind veraltet. Sag noch einmal „zeige Nummern“.")

    def click(self, number: int | None, window: Window, confirmed: bool) -> str | None:
        self._check(window)
        if self.elements:
            if number is None:
                raise ActionError("Welche Nummer? Sag zum Beispiel „klick 7“.")
            if not 1 <= number <= len(self.elements):
                raise ActionError(f"Es gibt nur die Nummern 1 bis {len(self.elements)}")
            element = self.elements[number - 1]
            if not self.uia.is_still_there(element):
                self.hide()
                raise ActionError("Die Ansicht hat sich geändert. Sag noch einmal „zeige Nummern“.")
            self._judge(element.name, confirmed)
            self.hide()
            try:
                if self.uia.invoke(element):
                    return element.name[:60] or None
            except Exception:
                # Manche Programme melden einen Fehler, obwohl der Klick ankam. Ein zweiter
                # Klick könnte doppelt auslösen, deshalb hier aufhören.
                log.warning("Invoke meldet einen Fehler", exc_info=True)
                return "Ausgelöst, das Programm hat aber keine Rückmeldung gegeben"
            self.desktop.click(*element.center, window.handle)
            return element.name[:60] or None

        left, top, right, bottom = self.region if number is None else cell(self.region, number)
        x, y = (left + right) // 2, (top + bottom) // 2
        self._judge(self.uia.name_at(x, y), confirmed)
        self.hide()
        self.desktop.click(x, y, window.handle)
        return None

    @staticmethod
    def _judge(name: str, confirmed: bool) -> None:
        decision = Guard.check_click_target(name)
        if decision.verdict is Verdict.BLOCK:
            raise ActionError(decision.reason)
        if decision.verdict is Verdict.CONFIRM and not confirmed:
            raise NeedsConfirmation(f"„{name[:40]}“ wirklich anklicken?")
