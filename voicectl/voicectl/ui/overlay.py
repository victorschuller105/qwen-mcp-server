"""Overlay mit tkinter: Meldungen, Nummern und Raster. Nimmt nie den Fokus oder Klicks an."""

from __future__ import annotations

import ctypes
import queue
import sys
import tkinter as tk

_KEY = "#010203"  # wird durchsichtig
_COLORS = {"info": "#8ab4f8", "ok": "#6dd58c", "error": "#f28b82", "confirm": "#fdd663", "listen": "#ff5f57"}


class Overlay:
    """show_*, toast und hide_* dürfen aus jedem Thread kommen, tkinter läuft im Hauptthread."""

    def __init__(self, enabled: bool = True, seconds: float = 3.5):
        self.enabled, self.seconds = enabled, seconds
        self._queue: queue.Queue = queue.Queue()
        self.root = tk.Tk()
        self.root.withdraw()
        self._toast = self.new_window(alpha=0.94)
        frame = tk.Frame(self._toast, bg="#202124")
        frame.pack()
        self._bar = tk.Frame(frame, width=5, bg=_COLORS["info"])
        self._bar.pack(side="left", fill="y")
        self._label = tk.Label(frame, bg="#202124", fg="#f1f3f4", font=("Segoe UI", 14), justify="left",
                               padx=18, pady=12, wraplength=640)
        self._label.pack(side="left")
        self._marks = self.new_window(transparent=True)
        self._canvas = tk.Canvas(self._marks, bg=_KEY, highlightthickness=0)
        self._canvas.pack(fill="both", expand=True)
        self._timers: dict[str, str] = {}
        self.root.after(20, self._pump)

    def new_window(self, alpha: float = 1.0, transparent: bool = False, click_through: bool = True,
                   on_top: bool = True) -> tk.Toplevel:
        """Rahmenloses Fenster, das nie den Fokus nimmt."""
        top = tk.Toplevel(self.root)
        top.withdraw()
        top.overrideredirect(True)
        top.attributes("-topmost", on_top)
        if sys.platform == "win32":
            top.attributes("-alpha", alpha)
            if transparent:
                top.attributes("-transparentcolor", _KEY)
            top.update_idletasks()
            user32 = ctypes.WinDLL("user32")
            user32.GetAncestor.restype = ctypes.c_void_p
            user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            hwnd = user32.GetAncestor(top.winfo_id(), 2)
            style = user32.GetWindowLongPtrW(hwnd, -20)
            style |= 0x08000000 | 0x80  # NOACTIVATE | TOOLWINDOW: kein Fokus, kein Alt+Tab
            if click_through:
                style |= 0x80000 | 0x20  # LAYERED | TRANSPARENT
            user32.SetWindowLongPtrW(hwnd, -20, style)
        return top

    # Aus beliebigen Threads ------------------------------------------------------

    def toast(self, text: str, kind: str = "info", seconds: float | None = None) -> None:
        if self.enabled or kind in ("confirm", "error"):
            self._queue.put((self._show_toast, text, kind, seconds or self.seconds))

    def hide_toast(self) -> None:
        self._queue.put((self._toast.withdraw,))

    def show_labels(self, labels: list[tuple[int, int, str]], seconds: float) -> None:
        self._queue.put((self._draw_labels, labels, seconds))

    def show_grid(self, rect: tuple[int, int, int, int], seconds: float) -> None:
        self._queue.put((self._draw_grid, rect, seconds))

    def hide_overlay(self) -> None:
        self._queue.put((self._marks.withdraw,))

    def call(self, fn, *args) -> None:
        self._queue.put((fn, *args))

    # Im Hauptthread ----------------------------------------------------------------

    def _pump(self) -> None:
        try:
            while True:
                fn, *args = self._queue.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(20, self._pump)

    def _later(self, name: str, seconds: float, fn) -> None:
        if name in self._timers:
            self.root.after_cancel(self._timers[name])
        self._timers[name] = self.root.after(int(seconds * 1000), fn)

    def _show_toast(self, text: str, kind: str, seconds: float) -> None:
        self._bar.configure(bg=_COLORS[kind])
        self._label.configure(text=text)
        self._toast.update_idletasks()
        width, height = self._toast.winfo_reqwidth(), self._toast.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - width) // 2
        y = self.root.winfo_screenheight() - height - 110
        self._toast.geometry(f"{width}x{height}+{x}+{y}")
        self._toast.deiconify()
        self._toast.lift()
        self._later("toast", seconds, self._toast.withdraw)

    def _place_marks(self, rect: tuple[int, int, int, int], seconds: float) -> None:
        left, top, right, bottom = rect
        self._marks.geometry(f"{right - left}x{bottom - top}+{left}+{top}")
        self._canvas.delete("all")
        self._marks.deiconify()
        self._marks.lift()
        self._later("marks", seconds, self._marks.withdraw)

    def _tag(self, x: int, y: int, text: str, size: int = 11, anchor: str = "nw") -> None:
        item = self._canvas.create_text(x + 3, y + 1, text=text, anchor=anchor, fill="#111111",
                                        font=("Segoe UI", size, "bold"))
        box = self._canvas.bbox(item)
        back = self._canvas.create_rectangle(box[0] - 3, box[1] - 1, box[2] + 3, box[3] + 1,
                                             fill=_COLORS["confirm"], outline="#111111")
        self._canvas.tag_lower(back, item)

    def _draw_labels(self, labels, seconds) -> None:
        left, top = min(x for x, _, _ in labels), min(y for _, y, _ in labels)
        right, bottom = max(x for x, _, _ in labels) + 60, max(y for _, y, _ in labels) + 40
        self._place_marks((left, top, right, bottom), seconds)
        for x, y, text in labels:
            self._tag(x - left, y - top, text)

    def _draw_grid(self, rect, seconds) -> None:
        self._place_marks(rect, seconds)
        width, height = rect[2] - rect[0], rect[3] - rect[1]
        size = max(7, min(28, min(width, height) // 12))
        for i in range(4):
            x, y = min(width * i // 3, width - 2), min(height * i // 3, height - 2)
            self._canvas.create_line(x, 0, x, height, fill=_COLORS["confirm"], width=2)
            self._canvas.create_line(0, y, width, y, fill=_COLORS["confirm"], width=2)
        for n in range(9):
            row, col = divmod(n, 3)
            # In die Ecke statt in die Mitte, damit das Ziel sichtbar bleibt
            self._tag(width * col // 3 + 4, height * row // 3 + 4, str(n + 1), size)
