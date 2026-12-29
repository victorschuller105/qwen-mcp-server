"""Echte Windows-Aufrufe gegen ein eigenes Testfenster. Läuft nur auf einem Windows-Desktop."""

import os
import subprocess
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("nur unter Windows", allow_module_level=True)

from voicectl import autostart
from voicectl.actions.apps import App, build_index, find_window, scan_system
from voicectl.desktop import ActionError, init_com, uia, win32
from voicectl.desktop.win32 import Win32Desktop, enable_dpi_awareness

FORM = r"""
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object Windows.Forms.Form; $f.Text = 'voicectl Testfenster'; $f.Width = 700; $f.Height = 450
$t = New-Object Windows.Forms.TextBox; $t.Multiline = $true; $t.Width = 600; $t.Height = 250; $t.Name = 'feld'
$t.AccessibleName = 'Textfeld'; $t.MaxLength = 0
$b = New-Object Windows.Forms.Button; $b.Text = 'Drück mich'; $b.Top = 280; $b.Width = 200; $b.Height = 40
$b.Add_Click({ $f.Text = 'geklickt' })
$f.Controls.Add($t); $f.Controls.Add($b); $f.Add_Shown({ $f.Activate(); $t.Focus() })
[Windows.Forms.Application]::Run($f)
"""


def own_process(test):
    """Wie in der App: eine tkinter-Oberfläche je Prozess.

    Mehrere Tk() nacheinander im selben Prozess scheitern in CI mitunter („Can't find a usable init.tcl“).
    """
    if os.environ.get("VOICECTL_OWN_PROCESS"):
        return test

    def run():
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", f"{__file__}::{test.__name__}"],
            env={**os.environ, "VOICECTL_OWN_PROCESS": "1", "PYTHONIOENCODING": "utf-8"},
            capture_output=True, encoding="utf-8", errors="replace", timeout=120,
        )
        assert done.returncode == 0 and "1 passed" in done.stdout, done.stdout + done.stderr

    run.__name__, run.__doc__ = test.__name__, test.__doc__
    return run


@pytest.fixture(scope="module")
def desktop():
    init_com()
    enable_dpi_awareness()
    return Win32Desktop()


def wait_for(check, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError("Zeit abgelaufen")


@pytest.fixture
def form(desktop, tmp_path):
    script = tmp_path / "form.ps1"
    script.write_text(FORM, encoding="utf-8-sig")
    process = subprocess.Popen(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", script],
                               creationflags=0x08000000)
    try:
        window = wait_for(lambda: next((w for w in desktop.windows() if w.title == "voicectl Testfenster"), None))
        assert desktop.activate(window.handle)
        time.sleep(0.3)
        yield window
    finally:
        process.kill()


def content(desktop, form):
    """Feldinhalt direkt lesen. Strg+A gibt es in mehrzeiligen WinForms-Feldern nicht."""
    elements = uia.clickable_elements(form.handle, desktop.rect(form.handle))
    field = next(e for e in elements if e.name == "Textfeld")
    return field.raw.GetCurrentPropertyValue(30045).replace("\r\n", "\n")  # UIA_ValueValuePropertyId


def test_describe_foreground(desktop, form):
    front = desktop.foreground()
    assert front.handle == form.handle and front.exe.lower() == "powershell.exe" and not front.elevated


def test_typing_umlauts_and_newline(desktop, form):
    text = "Grüße aus Köln, Straße 5 € – ÄÖÜß „Zitat“ 😀\nzweite Zeile @{}[]\\~|"
    desktop.type_text(text, form.handle, ("enter",))
    time.sleep(0.5)
    assert content(desktop, form) == text


def test_long_text_is_complete(desktop, form):
    text = "Wörter über Wörter " * 60
    desktop.type_text(text, form.handle)
    time.sleep(1)
    assert content(desktop, form) == text


def test_paste_restores_clipboard(desktop, form):
    desktop.set_clipboard("vorher")
    assert desktop.paste_text("eingefügt äöü", form.handle)
    assert desktop.get_clipboard() == "vorher"
    assert content(desktop, form) == "eingefügt äöü"


def test_typing_stops_in_wrong_window(desktop, form):
    with pytest.raises(ActionError):
        desktop.type_text("geheim", form.handle + 1)


def test_uia_numbers_and_invoke(desktop, form):
    elements = uia.clickable_elements(form.handle, desktop.rect(form.handle))
    button = next(e for e in elements if e.name == "Drück mich")
    assert uia.is_still_there(button)
    assert uia.name_at(*button.center) == "Drück mich"
    assert uia.invoke(button)
    wait_for(lambda: desktop.foreground().title == "geklickt", 5)


def test_mouse_click(desktop, form):
    elements = uia.clickable_elements(form.handle, desktop.rect(form.handle))
    desktop.click(*next(e for e in elements if e.name == "Drück mich").center, form.handle)
    wait_for(lambda: desktop.foreground().title == "geklickt", 5)


@own_process
def test_overlay_never_takes_focus(desktop, form):
    from voicectl.ui.overlay import Overlay

    overlay = Overlay()
    try:
        assert desktop.activate(form.handle)
        overlay.toast("Hallo", "ok", 5)
        overlay.show_grid(desktop.rect(form.handle), 5)
        end = time.monotonic() + 1
        while time.monotonic() < end:
            overlay.root.update()
            time.sleep(0.01)
        assert overlay._marks.winfo_viewable() and overlay._toast.winfo_viewable()
        assert desktop.foreground().handle == form.handle
        # Klicks gehen durch das Raster hindurch
        elements = uia.clickable_elements(form.handle, desktop.rect(form.handle))
        desktop.click(*next(e for e in elements if e.name == "Drück mich").center, form.handle)
        wait_for(lambda: overlay.root.update() or desktop.foreground().title == "geklickt", 5)
    finally:
        overlay.root.destroy()


def test_window_operations(desktop, form):
    desktop.window_op(form.handle, "maximize")
    time.sleep(0.5)
    big = desktop.rect(form.handle)
    desktop.window_op(form.handle, "restore")
    time.sleep(0.5)
    small = desktop.rect(form.handle)
    assert big[2] - big[0] > small[2] - small[0]
    desktop.window_op(form.handle, "minimize")
    time.sleep(0.5)
    assert desktop.activate(form.handle)
    desktop.window_op(form.handle, "close")
    wait_for(lambda: all(w.handle != form.handle for w in desktop.windows()), 5)


def test_find_window(desktop, form):
    assert find_window(desktop, App("x", exes={"powershell.exe"})).handle == form.handle
    assert find_window(desktop, App("voicectl Testfenster")).handle == form.handle


def test_scan_system():
    apps = build_index(scan_system())
    assert len(apps) > 10
    assert any("powershell.exe" in a.exes for a in apps)


def test_autostart_roundtrip():
    before = autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    autostart.set_enabled(False)
    assert not autostart.is_enabled()
    autostart.set_enabled(before)


def test_hook_sees_and_ignores_injected_keys(desktop):
    from voicectl.ui.hotkey import Hotkey

    events, seen = [], []
    hotkey = Hotkey("f13", events.append, lambda: False)
    original = hotkey.logic.on_key
    hotkey.logic.on_key = lambda vk, down, injected: seen.append((vk, down, injected)) or original(vk, down, injected)
    hotkey.start()
    try:
        time.sleep(0.5)
        desktop.press("esc")
        wait_for(lambda: len(seen) == 2, 5)
        assert seen == [(0x1B, True, True), (0x1B, False, True)] and events == []
    finally:
        hotkey.stop()


@own_process
def test_click_refuses_covered_spot(desktop, form):
    """Liegt etwas anderes darüber, darf der Klick nicht dort landen."""
    from voicectl.ui.overlay import Overlay

    overlay = Overlay()
    try:
        cover = overlay.new_window(click_through=False)
        left, top, right, bottom = desktop.rect(form.handle)
        cover.geometry(f"{right - left}x{bottom - top}+{left}+{top}")
        cover.deiconify()
        overlay.root.update()
        with pytest.raises(ActionError):
            desktop.click((left + right) // 2, (top + bottom) // 2, form.handle)
    finally:
        overlay.root.destroy()


@own_process
def test_widget_and_dot_keep_focus(desktop, form, tmp_path):
    from voicectl.ui.overlay import Overlay
    from voicectl.ui.widget import StatusDot, Widget

    overlay = Overlay()
    try:
        dot = StatusDot(overlay, "top-right")
        widget = Widget(overlay, "right ctrl", tmp_path / "w.json")
        dot.set_state("ready")
        overlay.root.update()
        assert dot.window.winfo_viewable() and widget.window.winfo_viewable()
        # Ein neuer Prozess darf beim Start nach vorne kommen. Danach nie wieder, auch nicht beim Einblenden.
        assert desktop.activate(form.handle)
        widget.show(False)
        overlay.root.update()
        widget.show(True)
        dot.set_state("listening")
        overlay.root.update()
        assert desktop.foreground().handle == form.handle, "Einblenden nimmt den Fokus"
        # Einklappen per echtem Mausklick
        height = widget.window.winfo_height()
        x = widget.fold.winfo_rootx() + widget.fold.winfo_width() // 2
        y = widget.fold.winfo_rooty() + widget.fold.winfo_height() // 2
        win32._SetCursorPos(x, y)
        win32._send([win32._mouse(0x2), win32._mouse(0x4)])
        wait_for(lambda: overlay.root.update() or widget.window.winfo_height() < height, 5)
        assert desktop.foreground().handle == form.handle, "Anklicken nimmt den Fokus"
    finally:
        overlay.root.destroy()


def test_desktop_shortcut():
    from voicectl import shortcut

    path = shortcut.create()
    try:
        assert path.name == "Sprachsteuerung.lnk" and path.exists()
    finally:
        path.unlink(missing_ok=True)


@own_process
def test_handsfree_in_the_real_app(monkeypatch):
    """F12: ein Befehl wird ausgeführt, ein Gespräch nur angezeigt, danach ist das Mikrofon zu."""
    import time

    import numpy as np
    from test_parts import FakeMic

    from voicectl import app as module
    from voicectl.audio.vad import Endpointer

    def probabilities(audio):
        return np.array([audio[i:i + 512].mean() for i in range(0, len(audio), 512)])

    monkeypatch.setattr(module, "trim", lambda audio: audio)
    monkeypatch.setattr(module, "Endpointer", lambda ms, early_ms=0: Endpointer(ms, probabilities, early_ms))
    app = module.VoiceApp()
    try:
        app.post("toggle")
        assert not app.free  # vor dem Laden wirkungslos

        said = ["Rechne 38 minus 9.", "Wir haben gestern über Musik gesprochen."]
        seen = []

        class Engine:
            def transcribe(self, audio, dictation):
                return said.pop(0)

        class Mic(FakeMic):
            def audio(self):
                self.tick(2)
                if not self.todo:
                    app.post("toggle")
                return self.rec.audio()

        app.engine = Engine()
        app.recorder = mic = Mic([(0, 2), (1, 1), (0, 2), (1, 1), (0, 3)])
        monkeypatch.setattr(app.widget, "set_last", lambda *a: seen.append(a))
        app.post("toggle")
        assert app.free
        app._listen_free()
        assert not app.free and not mic.open and not said
        for _ in range(20):
            app.overlay.root.update()
            time.sleep(0.02)
        assert app.controller.last_calc is not None
        assert seen == [("Rechne 38 minus 9.",), ("Wir haben gestern über Musik gesprochen.", False)]
    finally:
        app.overlay.root.destroy()
