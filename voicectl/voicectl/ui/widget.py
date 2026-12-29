"""Statuspunkt in der Bildschirmecke und Befehls-Widget auf dem Desktop."""

from __future__ import annotations

import json
import logging
import tkinter as tk
from pathlib import Path

from ..cheatsheet import CHEATSHEET, PATTERN
from .overlay import Overlay
from .tray import COLORS

log = logging.getLogger(__name__)
_BG, _FG, _DIM, _ACCENT = "#202124", "#f1f3f4", "#9aa0a6", "#8ab4f8"
_KEY = "#010203"
KEY_NAMES = {"right ctrl": "Strg rechts", "left ctrl": "Strg links", "right shift": "Umschalt rechts",
             "caps lock": "Feststelltaste"}


class StatusDot:
    """Klein, immer sichtbar, lässt Klicks durch. Farben wie das Tray-Symbol, nur bereit = grün."""

    SIZE = 14
    COLORS = {**COLORS, "ready": "#22c55e", "dictation": "#22c55e"}

    def __init__(self, overlay: Overlay, corner: str):
        self.window = overlay.new_window(transparent=True)
        self.window.configure(bg=_KEY)
        self.canvas = tk.Canvas(self.window, width=self.SIZE, height=self.SIZE, bg=_KEY, highlightthickness=0)
        self.canvas.pack()
        self.dot = self.canvas.create_oval(2, 2, self.SIZE - 2, self.SIZE - 2, outline="#1f2937", fill=COLORS["off"])
        x = 8 if corner == "top-left" else self.window.winfo_screenwidth() - self.SIZE - 8
        self.window.geometry(f"{self.SIZE}x{self.SIZE}+{x}+6")
        self.window.deiconify()

    def set_state(self, state: str) -> None:
        self.canvas.itemconfigure(self.dot, fill=self.COLORS[state])
        self.window.lift()


class Widget:
    """Befehlsliste. Verschiebbar, einklappbar, nimmt dem aktiven Programm nie den Fokus."""

    def __init__(self, overlay: Overlay, hotkey: str, state_file: Path, on_top: bool = True,
                 toggle: str = ""):
        self.state_file = state_file
        self.state = {"x": None, "y": None, "open": True, "visible": True, **self._read()}
        self.window = overlay.new_window(click_through=False, on_top=on_top)
        self.window.configure(bg="#3c4043")
        frame = tk.Frame(self.window, bg=_BG)
        frame.pack(padx=1, pady=1)

        head = tk.Frame(frame, bg=_BG)
        head.pack(fill="x", padx=10, pady=(7, 3))
        self.lamp = tk.Label(head, text="●", bg=_BG, fg=COLORS["off"], font=("Segoe UI", 11))
        self.lamp.pack(side="left")
        title = tk.Label(head, text="Sprachbefehle", bg=_BG, fg=_FG, font=("Segoe UI", 11, "bold"))
        title.pack(side="left", padx=5)
        close = tk.Label(head, text="✕", bg=_BG, fg=_DIM, font=("Segoe UI", 10), cursor="hand2", padx=5)
        close.pack(side="right")
        close.bind("<Button-1>", lambda _: self.show(False))
        self.fold = tk.Label(head, bg=_BG, fg=_DIM, font=("Segoe UI", 10), cursor="hand2", padx=5)
        self.fold.pack(side="right")
        self.fold.bind("<Button-1>", lambda _: self._set_open(not self.state["open"]))

        hint = f"Halte „{KEY_NAMES.get(hotkey, hotkey)}“ und sprich"
        if toggle:
            hint += f"\n{toggle.upper()}: dauerhaft zuhören an/aus"
        self.last = tk.Label(frame, text=hint, bg=_BG, fg=_ACCENT, anchor="w",
                             justify="left", font=("Segoe UI", 9), wraplength=310)
        self.last.pack(fill="x", padx=12, pady=(0, 6))

        self.body = tk.Frame(frame, bg=_BG)
        tk.Label(self.body, text=PATTERN, bg="#303134", fg=_FG, font=("Segoe UI", 9), pady=4).pack(
            fill="x", padx=10, pady=(0, 4))
        for heading, pattern, examples in CHEATSHEET:
            row = tk.Frame(self.body, bg=_BG)
            row.pack(fill="x", padx=12, pady=(3, 0))
            tk.Label(row, text=heading, bg=_BG, fg=_ACCENT, font=("Segoe UI", 9, "bold")).pack(side="left")
            tk.Label(row, text=pattern, bg=_BG, fg=_DIM, font=("Segoe UI", 8)).pack(side="left", padx=6)
            tk.Label(self.body, text=" · ".join(examples), bg=_BG, fg=_FG, anchor="w", justify="left",
                     font=("Segoe UI", 9), wraplength=310).pack(fill="x", padx=12)
        tk.Frame(self.body, bg=_BG, height=8).pack()

        for part in (head, title, self.lamp, self.last):
            part.bind("<Button-1>", self._grab)
            part.bind("<B1-Motion>", self._drag)
            part.bind("<ButtonRelease-1>", lambda _: self._save())
        self._grip = (0, 0)
        self._set_open(self.state["open"])
        self._place()
        if self.state["visible"]:
            self.window.deiconify()

    @property
    def visible(self) -> bool:
        return self.state["visible"]

    def show(self, visible: bool) -> None:
        self.state["visible"] = visible
        if visible:
            self._place()
            self.window.deiconify()
            self.window.lift()
        else:
            self.window.withdraw()
        self._save()

    def set_state(self, state: str) -> None:
        self.lamp.configure(fg=StatusDot.COLORS[state])

    def set_last(self, transcript: str, understood: bool = True) -> None:
        self.last.configure(text=f"{'Verstanden' if understood else 'Kein Befehl'}: „{transcript[:120]}“")

    def set_time(self, seconds: float) -> None:
        self.last.configure(text=f"{self.last.cget('text')}  ({f'{seconds:.1f}'.replace('.', ',')} s)")

    def _set_open(self, is_open: bool) -> None:
        self.state["open"] = is_open
        if is_open:
            self.body.pack(fill="both")
        else:
            self.body.pack_forget()
        self.fold.configure(text="–" if is_open else "＋")
        self.window.update_idletasks()
        self.window.geometry("")  # Größe wieder dem Inhalt überlassen
        self._save()

    def _place(self) -> None:
        self.window.update_idletasks()
        width, height = self.window.winfo_reqwidth(), self.window.winfo_reqheight()
        screen_w, screen_h = self.window.winfo_screenwidth(), self.window.winfo_screenheight()
        x, y = self.state["x"], self.state["y"]
        # Liegt die gemerkte Stelle nicht mehr auf dem (Haupt-)Bildschirm, zurück an den rechten Rand
        if not (isinstance(x, int) and isinstance(y, int) and 0 <= x < screen_w - 60 and 0 <= y < screen_h - 60):
            x, y = screen_w - width - 16, min(40, max(0, screen_h - height))
        self.window.geometry(f"+{x}+{y}")

    def _grab(self, event) -> None:
        self._grip = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())

    def _drag(self, event) -> None:
        self.state["x"], self.state["y"] = event.x_root - self._grip[0], event.y_root - self._grip[1]
        self.window.geometry(f"+{self.state['x']}+{self.state['y']}")

    def _read(self) -> dict:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps(self.state), encoding="utf-8")
        except OSError:
            log.warning("Widget-Position nicht gespeichert", exc_info=True)
