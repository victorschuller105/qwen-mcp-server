from pathlib import Path

import pytest

from voicectl.actions.apps import AppIndex, build_index
from voicectl.config import load_commands, load_settings
from voicectl.controller import Controller
from voicectl.desktop import ActionError
from voicectl.policy.guard import Window

NOTEPAD = Window(1, "Unbenannt – Editor", "notepad.exe")
CHROME = Window(2, "Neuer Tab - Google Chrome", "chrome.exe")
REKORDBOX = Window(3, "rekordbox", "rekordbox.exe")
TRADING = Window(4, "BTCUSD", "TradingView.exe")

INSTALLED = [
    {"s": "start", "n": "Google Chrome", "t": "Chrome"},
    {"s": "lnk", "n": "Google Chrome", "t": r"C:\x\Google Chrome.lnk", "e": r"C:\p\chrome.exe"},
    {"s": "start", "n": "rekordbox 7", "t": r"{6D809377}\rekordbox\rekordbox.exe"},
    {"s": "start", "n": "Uninstall rekordbox 7", "t": "uninst"},
    {"s": "start", "n": "Word", "t": "Microsoft.Office.WINWORD.EXE.15"},
    {"s": "start", "n": "WordPad", "t": "wordpad"},
    {"s": "start", "n": "Visual Studio Code", "t": "vscode"},
    {"s": "start", "n": "Visual Studio 2022", "t": "vs"},
    {"s": "start", "n": "Spotify", "t": "Spotify.exe"},
    {"s": "path", "n": "firefox", "t": r"C:\p\firefox.exe", "e": r"C:\p\firefox.exe"},
]


class FakeDesktop:
    """Zeichnet Aktionen auf, statt sie auszuführen."""

    def __init__(self):
        self.front = NOTEPAD
        self.open_windows = [NOTEPAD, CHROME]
        self.log = []
        self.clipboard = None
        self.volume = 50

    def foreground(self):
        return self.front

    def windows(self):
        return self.open_windows

    def rect(self, handle):
        return (0, 0, 900, 600)

    def activate(self, handle):
        self.log.append(("activate", handle))
        self.front = next(w for w in self.open_windows if w.handle == handle)
        return True

    def type_text(self, text, handle, newline=("shift", "enter")):
        if handle != self.front.handle:
            raise ActionError("falsches Fenster")
        self.log.append(("type", text))

    def paste_text(self, text, handle):
        self.log.append(("paste", text))
        return True

    def set_clipboard(self, text, transient=False):
        self.clipboard = text

    def get_volume(self):
        return self.volume

    def set_volume(self, percent):
        self.volume = percent

    def wait_modifiers_released(self):
        pass

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args: self.log.append((name, *args))


class FakeUi:
    def __init__(self):
        self.toasts = []
        self.calls = []

    def toast(self, text, kind="info", seconds=None):
        self.toasts.append((kind, text))

    @property
    def last(self):
        return self.toasts[-1]

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture(autouse=True)
def isolated_user_dir(tmp_path, monkeypatch):
    monkeypatch.setattr("voicectl.config.user_dir", lambda: tmp_path / "user")


@pytest.fixture
def settings():
    return load_settings()


@pytest.fixture
def apps():
    index = AppIndex(load_commands()["apps"], {}, Path("unbenutzt"))
    index.installed = build_index(INSTALLED)
    return index


@pytest.fixture
def ctl(settings, apps):
    history = []
    c = Controller(settings, load_commands(), FakeDesktop(), apps, FakeUi(),
                   history=lambda *a: history.append(a), clock=Clock())
    c.log = history
    c.overlay.clock = c.clock
    return c
