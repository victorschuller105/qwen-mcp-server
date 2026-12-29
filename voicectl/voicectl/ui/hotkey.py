"""Push-to-Talk über einen Tastatur-Hook. Im Hook passiert nur das Nötigste."""

from __future__ import annotations

from collections.abc import Callable

# Rechts-Alt fehlt: AltGr meldet Windows als Strg+Alt, das würde jede Aufnahme abbrechen.
KEYS = {
    "right ctrl": 0xA3, "left ctrl": 0xA2, "right shift": 0xA1, "caps lock": 0x14,
    "pause": 0x13, "scroll lock": 0x91, "insert": 0x2D,
    **{f"f{n}": 0x6F + n for n in range(1, 25)},
}
MOUSE = {"mouse4": 1, "mouse5": 2}  # XBUTTON1 / XBUTTON2
_INJECTED = 0x10
_ENTER, _ESC = 0x0D, 0x1B
_MODIFIERS = {0xA1, 0xA2, 0xA3}
_DOWN, _UP = (0x100, 0x104), (0x101, 0x105)


class HotkeyLogic:
    """Zustandsautomat ohne Windows-Abhängigkeit. on_key liefert True = Taste verschlucken."""

    def __init__(self, vk: int | None, post: Callable[[str], None], awaiting: Callable[[], bool],
                 toggle_vk: int | None = None):
        self.toggle_vk = toggle_vk
        self.vk, self.post, self.awaiting = vk, post, awaiting
        self.held = False
        self._swallow_up: set[int] = set()

    def set_held(self, held: bool) -> None:
        if held != self.held:
            self.held = held
            self.post("press" if held else "release")

    def on_key(self, vk: int, down: bool, injected: bool) -> bool:
        if injected:  # eigene und fremde simulierte Eingaben zählen nie als Bedienung
            return False
        if vk == self.toggle_vk and down and vk not in self._swallow_up:
            self.post("toggle")
            self._swallow_up.add(vk)
            return True
        if vk == self.vk:
            self.set_held(down)
            # Feststelltaste, Pause oder F-Tasten sollen nicht nebenbei umschalten. Strg und
            # Umschalt bleiben durchlässig, damit Tastenkürzel weiter gehen.
            return vk not in _MODIFIERS
        if not down:
            if vk in self._swallow_up:
                self._swallow_up.discard(vk)
                return True
            return False
        if vk in self._swallow_up:  # Tastenwiederholung
            return True
        if vk in (_ENTER, _ESC) and self.awaiting():
            self.post("confirm" if vk == _ENTER else "cancel")
            self._swallow_up.add(vk)
            return True
        if self.held:  # Rechts-Strg + C ist ein Tastenkürzel, keine Sprache
            self.post("abort")
        return False


class Hotkey:
    def __init__(self, name: str, post: Callable[[str], None], awaiting: Callable[[], bool],
                 toggle: str = ""):
        from pynput import keyboard, mouse

        name = name.strip().lower()
        if name not in KEYS and name not in MOUSE:
            raise ValueError(f"Unbekannte Taste „{name}“. Möglich: {', '.join([*KEYS, *MOUSE])}")
        toggle = toggle.strip().lower()
        if toggle and (toggle not in KEYS or toggle == name):
            raise ValueError(f"toggle_key „{toggle}“ geht nicht. Möglich: {', '.join(k for k in KEYS if k != name)}")
        self.logic = HotkeyLogic(KEYS.get(name), post, awaiting, KEYS.get(toggle))
        self._button = MOUSE.get(name)
        self._keyboard = keyboard.Listener(win32_event_filter=self._on_key)
        self._listeners = [self._keyboard]
        if self._button:
            self._mouse = mouse.Listener(win32_event_filter=self._on_mouse)
            self._listeners.append(self._mouse)

    def start(self) -> None:
        for listener in self._listeners:
            listener.start()

    def stop(self) -> None:
        for listener in self._listeners:
            listener.stop()

    def _on_key(self, msg, data) -> bool:
        if msg in _DOWN or msg in _UP:
            if self.logic.on_key(data.vkCode, msg in _DOWN, bool(data.flags & _INJECTED)):
                self._keyboard.suppress_event()
        return False

    def _on_mouse(self, msg, data) -> bool:
        if msg in (0x20B, 0x20C) and data.mouseData >> 16 == self._button and not data.flags & 1:
            self.logic.set_held(msg == 0x20B)
            self._mouse.suppress_event()  # sonst blättert der Browser zurück
        return False
