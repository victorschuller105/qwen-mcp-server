"""Windows-Aufrufe über ctypes: Fenster, Tastatur, Maus, Zwischenablage, Lautstärke.

Eigene WinDLL-Instanzen, weil pynput die argtypes der globalen ctypes.windll verändert.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import time
from ctypes import wintypes as w

from ..policy.guard import Window
from . import ActionError

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

ULONG_PTR = ctypes.c_size_t
ENUM_PROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _InputUnion(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _InputUnion)]


def _proto(dll, name, restype, *argtypes):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = restype, argtypes
    return fn


_SendInput = _proto(user32, "SendInput", w.UINT, w.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_GetForegroundWindow = _proto(user32, "GetForegroundWindow", w.HWND)
_SetForegroundWindow = _proto(user32, "SetForegroundWindow", w.BOOL, w.HWND)
_AttachThreadInput = _proto(user32, "AttachThreadInput", w.BOOL, w.DWORD, w.DWORD, w.BOOL)
_BringWindowToTop = _proto(user32, "BringWindowToTop", w.BOOL, w.HWND)
_GetThreadProcessId = _proto(user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
_GetWindowTextW = _proto(user32, "GetWindowTextW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
_GetClassNameW = _proto(user32, "GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
_EnumWindows = _proto(user32, "EnumWindows", w.BOOL, ENUM_PROC, w.LPARAM)
_IsWindow = _proto(user32, "IsWindow", w.BOOL, w.HWND)
_IsWindowVisible = _proto(user32, "IsWindowVisible", w.BOOL, w.HWND)
_IsIconic = _proto(user32, "IsIconic", w.BOOL, w.HWND)
_GetWindow = _proto(user32, "GetWindow", w.HWND, w.HWND, w.UINT)
_GetWindowLongPtrW = _proto(user32, "GetWindowLongPtrW", ctypes.c_ssize_t, w.HWND, ctypes.c_int)
_GetWindowRect = _proto(user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_ShowWindowAsync = _proto(user32, "ShowWindowAsync", w.BOOL, w.HWND, ctypes.c_int)
_PostMessageW = _proto(user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_GetAsyncKeyState = _proto(user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
_GetAncestor = _proto(user32, "GetAncestor", w.HWND, w.HWND, w.UINT)
_WindowFromPoint = _proto(user32, "WindowFromPoint", w.HWND, w.POINT)
_SetCursorPos = _proto(user32, "SetCursorPos", w.BOOL, ctypes.c_int, ctypes.c_int)
_OpenClipboard = _proto(user32, "OpenClipboard", w.BOOL, w.HWND)
_CloseClipboard = _proto(user32, "CloseClipboard", w.BOOL)
_EmptyClipboard = _proto(user32, "EmptyClipboard", w.BOOL)
_GetClipboardData = _proto(user32, "GetClipboardData", w.HANDLE, w.UINT)
_SetClipboardData = _proto(user32, "SetClipboardData", w.HANDLE, w.UINT, w.HANDLE)
_IsFormatAvailable = _proto(user32, "IsClipboardFormatAvailable", w.BOOL, w.UINT)
_CountFormats = _proto(user32, "CountClipboardFormats", ctypes.c_int)
_RegisterFormat = _proto(user32, "RegisterClipboardFormatW", w.UINT, w.LPCWSTR)
_OpenProcess = _proto(kernel32, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_CloseHandle = _proto(kernel32, "CloseHandle", w.BOOL, w.HANDLE)
_QueryImageName = _proto(kernel32, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD,
                         w.LPWSTR, ctypes.POINTER(w.DWORD))
_GetCurrentProcess = _proto(kernel32, "GetCurrentProcess", w.HANDLE)
_GetCurrentThreadId = _proto(kernel32, "GetCurrentThreadId", w.DWORD)
_GlobalAlloc = _proto(kernel32, "GlobalAlloc", w.HGLOBAL, w.UINT, ctypes.c_size_t)
_GlobalFree = _proto(kernel32, "GlobalFree", w.HGLOBAL, w.HGLOBAL)
_GlobalLock = _proto(kernel32, "GlobalLock", w.LPVOID, w.HGLOBAL)
_GlobalUnlock = _proto(kernel32, "GlobalUnlock", w.BOOL, w.HGLOBAL)
_CreateEventW = _proto(kernel32, "CreateEventW", w.HANDLE, w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR)
_OpenEventW = _proto(kernel32, "OpenEventW", w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
_SetEvent = _proto(kernel32, "SetEvent", w.BOOL, w.HANDLE)
_WaitForSingleObject = _proto(kernel32, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
_CreateMutexW = _proto(kernel32, "CreateMutexW", w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
_OpenProcessToken = _proto(advapi32, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE))
_GetTokenInformation = _proto(advapi32, "GetTokenInformation", w.BOOL, w.HANDLE, ctypes.c_int,
                              w.LPVOID, w.DWORD, ctypes.POINTER(w.DWORD))

KEYUP, UNICODE, EXTENDED = 0x2, 0x4, 0x1
VK = {
    "enter": 0x0D, "tab": 0x09, "shift": 0x10, "ctrl": 0x11, "alt": 0x12, "esc": 0x1B,
    "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "delete": 0x2E, "win": 0x5B, "f5": 0x74, "f9": 0x78,
    "media_next": 0xB0, "media_previous": 0xB1, "media_play_pause": 0xB3,
}
_EXTENDED_KEYS = {0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E, 0x5B, 0xB0, 0xB1, 0xB3}
_MODIFIERS = (0x10, 0x11, 0x12, 0x5B, 0x5C)
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
CF_UNICODETEXT = 13


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    if vk in _EXTENDED_KEYS:
        flags |= EXTENDED
    return INPUT(type=1, ki=KEYBDINPUT(vk, scan, flags, 0, 0))


def _mouse(flags: int, data: int = 0) -> INPUT:
    return INPUT(type=0, mi=MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0))


def _send(events: list[INPUT]) -> None:
    array = (INPUT * len(events))(*events)
    if _SendInput(len(events), array, ctypes.sizeof(INPUT)) != len(events):
        raise ActionError("Windows hat die Eingabe abgelehnt")


def enable_dpi_awareness() -> None:
    """Physische Pixel verwenden, sonst sitzen Overlay und Klicks bei Skalierung daneben."""
    try:
        fn = _proto(user32, "SetProcessDpiAwarenessContext", w.BOOL, ctypes.c_void_p)
        fn(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except AttributeError:
        user32.SetProcessDPIAware()


def acquire_single_instance():
    """Mutex-Handle oder None, wenn voicectl schon läuft."""
    handle = _CreateMutexW(None, False, "Local\\voicectl-single-instance")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        _CloseHandle(handle)
        return None
    return handle


_QUIT_EVENT = "Local\\voicectl-quit"


def create_quit_event():
    return _CreateEventW(None, False, False, _QUIT_EVENT)


def wait_for_quit(event) -> None:
    """Blockiert, bis das Desktop-Symbol erneut angeklickt wurde."""
    _WaitForSingleObject(event, 0xFFFFFFFF)


def request_quit() -> bool:
    """Laufendes voicectl beenden. False, wenn keins läuft."""
    event = _OpenEventW(0x2, False, _QUIT_EVENT)  # EVENT_MODIFY_STATE
    if not event:
        return False
    _SetEvent(event)
    _CloseHandle(event)
    return True


def _is_elevated(process: int) -> bool:
    token = w.HANDLE()
    if not _OpenProcessToken(process, 0x8, ctypes.byref(token)):
        return True  # Zugriff verweigert: höher berechtigt als wir
    try:
        value, size = w.DWORD(), w.DWORD()
        ok = _GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(size))
        return bool(value.value) if ok else True
    finally:
        _CloseHandle(token)


class Win32Desktop:
    def __init__(self) -> None:
        self._self_elevated = _is_elevated(_GetCurrentProcess())

    # Fenster --------------------------------------------------------------

    def describe(self, hwnd: int | None) -> Window:
        if not hwnd:
            return Window()
        title = ctypes.create_unicode_buffer(512)
        _GetWindowTextW(hwnd, title, 512)
        pid = w.DWORD()
        _GetThreadProcessId(hwnd, ctypes.byref(pid))
        exe, elevated = "", not self._self_elevated
        process = _OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
        if process:
            try:
                path, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
                if _QueryImageName(process, 0, path, ctypes.byref(size)):
                    exe = os.path.basename(path.value)
                elevated = not self._self_elevated and _is_elevated(process)
            finally:
                _CloseHandle(process)
        return Window(int(hwnd), title.value, exe, elevated)

    def foreground(self) -> Window:
        return self.describe(_GetForegroundWindow())

    def windows(self) -> list[Window]:
        """Sichtbare Hauptfenster in Z-Reihenfolge, wie in Alt+Tab."""
        found: list[int] = []

        @ENUM_PROC
        def collect(hwnd, _):
            if not _IsWindowVisible(hwnd) or _GetWindow(hwnd, 4):  # GW_OWNER
                return True
            if _GetWindowLongPtrW(hwnd, -20) & 0x80:  # WS_EX_TOOLWINDOW
                return True
            cloaked = w.DWORD()
            dwmapi.DwmGetWindowAttribute(w.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
            if not cloaked.value and self._class_name(hwnd) not in _SHELL_CLASSES:
                found.append(hwnd)
            return True

        _EnumWindows(collect, 0)
        return [x for x in map(self.describe, found) if x.title]

    @staticmethod
    def _class_name(hwnd: int) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        _GetClassNameW(hwnd, buffer, 256)
        return buffer.value

    def rect(self, handle: int) -> tuple[int, int, int, int]:
        r = w.RECT()
        # Sichtbarer Rahmen ohne den unsichtbaren Schattenrand von Windows 10/11
        if dwmapi.DwmGetWindowAttribute(w.HWND(handle), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
            _GetWindowRect(handle, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def activate(self, handle: int) -> bool:
        if _IsIconic(handle):
            _ShowWindowAsync(handle, 9)  # SW_RESTORE
            time.sleep(0.15)
        # Windows erlaubt den Fokuswechsel nur dem Prozess mit der letzten Eingabe.
        _send([_mouse(0)])
        _SetForegroundWindow(handle)
        if self._wait_foreground(handle):
            return True
        own, other = _GetCurrentThreadId(), _GetThreadProcessId(_GetForegroundWindow(), None)
        _AttachThreadInput(own, other, True)
        try:
            _BringWindowToTop(handle)
            _SetForegroundWindow(handle)
        finally:
            _AttachThreadInput(own, other, False)
        return self._wait_foreground(handle)

    @staticmethod
    def _wait_foreground(handle: int, seconds: float = 0.4) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if _GetForegroundWindow() == handle:
                return True
            time.sleep(0.02)
        return False

    def window_op(self, handle: int, op: str) -> None:
        if not _IsWindow(handle) or self._class_name(handle) in _SHELL_CLASSES:
            raise ActionError("Es ist kein Fenster aktiv")
        if op == "close":
            if not _PostMessageW(handle, 0x10, 0, 0):  # WM_CLOSE, die App darf nachfragen
                raise ActionError("Das Fenster lässt sich nicht schließen")
        elif op in ("left", "right"):
            self.press("win", op)
        else:
            _ShowWindowAsync(handle, {"minimize": 6, "maximize": 3, "restore": 9}[op])

    # Tastatur und Maus -----------------------------------------------------

    def wait_modifiers_released(self, seconds: float = 8.0) -> None:
        """Sonst wird aus getipptem Text mit gehaltener Strg-Taste ein Tastenkürzel."""
        end = time.monotonic() + seconds
        while any(_GetAsyncKeyState(vk) & 0x8000 for vk in _MODIFIERS):
            if time.monotonic() > end:
                raise ActionError("Bitte erst Strg, Alt, Umschalt und Windows-Taste loslassen")
            time.sleep(0.02)

    def press(self, *keys: str) -> None:
        codes = [VK[k] if k in VK else ord(k.upper()) for k in keys]
        _send([_key(c) for c in codes] + [_key(c, flags=KEYUP) for c in reversed(codes)])

    def type_text(self, text: str, handle: int, newline: tuple[str, ...] = ("shift", "enter")) -> None:
        """Unicode-Eingabe, unabhängig vom Tastaturlayout. Bricht bei Fensterwechsel ab."""
        lines = text.split("\n")
        for n, line in enumerate(lines):
            raw = line.encode("utf-16-le")
            units = [int.from_bytes(raw[i: i + 2], "little") for i in range(0, len(raw), 2)]
            for i in range(0, len(units), 16):
                self._require_foreground(handle)
                _send([_key(scan=u, flags=UNICODE | up) for u in units[i: i + 16] for up in (0, KEYUP)])
                time.sleep(0.008)
            if n < len(lines) - 1:
                self._require_foreground(handle)
                self.press(*newline)
                time.sleep(0.01)

    @staticmethod
    def _require_foreground(handle: int) -> None:
        if _GetForegroundWindow() != handle:
            raise ActionError("Das Fenster hat gewechselt, ich habe aufgehört zu schreiben")

    def paste_text(self, text: str, handle: int) -> bool:
        """Über die Zwischenablage einfügen. False, wenn ihr Inhalt nicht rettbar wäre."""
        saved = self.get_clipboard()
        if saved is None and _CountFormats() > 0:
            return False  # Bild oder Dateien: nicht überschreiben
        self.set_clipboard(text, transient=True)
        try:
            self._require_foreground(handle)
            self.press("ctrl", "v")
            time.sleep(0.5)  # die App liest die Zwischenablage erst nach dem Tastendruck
        finally:
            self.set_clipboard(saved or "", transient=True)
        return True

    def scroll(self, notches: int) -> None:
        for _ in range(abs(notches)):
            _send([_mouse(0x800, 120 if notches > 0 else -120)])
            time.sleep(0.01)

    def move_to_center(self, handle: int) -> None:
        """Das Mausrad wirkt auf das Fenster unter dem Zeiger."""
        left, top, right, bottom = self.rect(handle)
        _SetCursorPos((left + right) // 2, (top + bottom) // 2)

    def click(self, x: int, y: int, handle: int) -> None:
        """Klickt nur, wenn an dieser Stelle wirklich das gemeinte Programm liegt."""
        at_point = _WindowFromPoint(w.POINT(x, y))
        target, hit = w.DWORD(), w.DWORD()
        _GetThreadProcessId(handle, ctypes.byref(target))
        _GetThreadProcessId(at_point, ctypes.byref(hit))
        # Gleicher Prozess: auch Menüs. Gleiches Hauptfenster: Store-Apps, deren Inhalt ein anderer Prozess zeichnet
        if target.value != hit.value and _GetAncestor(at_point, 2) != handle:
            raise ActionError("Ein anderes Fenster verdeckt diese Stelle, zum Beispiel die Befehlsliste")
        if not _SetCursorPos(x, y):
            raise ActionError("Die Maus lässt sich nicht bewegen")
        time.sleep(0.03)
        _send([_mouse(0x2), _mouse(0x4)])

    # Zwischenablage -----------------------------------------------------------

    @staticmethod
    def _open_clipboard() -> None:
        for _ in range(20):
            if _OpenClipboard(None):
                return
            time.sleep(0.025)
        raise ActionError("Die Zwischenablage ist gerade belegt")

    def get_clipboard(self) -> str | None:
        self._open_clipboard()
        try:
            if not _IsFormatAvailable(CF_UNICODETEXT):
                return None
            handle = _GetClipboardData(CF_UNICODETEXT)
            pointer = _GlobalLock(handle) if handle else None
            if not pointer:
                return None
            try:
                return ctypes.wstring_at(pointer)
            finally:
                _GlobalUnlock(handle)
        finally:
            _CloseClipboard()

    def set_clipboard(self, text: str, transient: bool = False) -> None:
        """transient hält den Text aus dem Verlauf (Win+V) und der Cloud-Synchronisierung."""
        self._open_clipboard()
        try:
            _EmptyClipboard()
            if text:
                self._put(CF_UNICODETEXT, text.encode("utf-16-le") + b"\0\0")
            if text and transient:
                self._put(_RegisterFormat("ExcludeClipboardContentFromMonitorProcessing"), b"\0" * 4)
        finally:
            _CloseClipboard()

    @staticmethod
    def _put(fmt: int, data: bytes) -> None:
        handle = _GlobalAlloc(0x2, len(data))
        pointer = _GlobalLock(handle) if handle else None
        if not pointer:
            raise ActionError("Zu wenig Speicher für die Zwischenablage")
        ctypes.memmove(pointer, data, len(data))
        _GlobalUnlock(handle)
        if not _SetClipboardData(fmt, handle):
            _GlobalFree(handle)
            raise ActionError("Die Zwischenablage hat den Text abgelehnt")

    # System ---------------------------------------------------------------------

    @staticmethod
    def open(target: str) -> None:
        try:
            if target.lower().startswith("shell:"):
                subprocess.Popen([os.path.join(os.environ["SystemRoot"], "explorer.exe"), target])
            else:
                os.startfile(target)
        except OSError as e:
            raise ActionError("Das Programm ließ sich nicht starten") from e

    @staticmethod
    def shutdown(*args: str) -> None:
        exe = os.path.join(os.environ["SystemRoot"], "System32", "shutdown.exe")
        done = subprocess.run([exe, *args], capture_output=True, creationflags=0x08000000)
        if done.returncode:
            raise ActionError("Windows hat den Befehl abgelehnt")

    @staticmethod
    def _endpoint():
        from pycaw.utils import AudioUtilities

        try:
            return AudioUtilities.GetSpeakers().EndpointVolume
        except Exception as e:  # COM-Fehler: kein Ausgabegerät
            raise ActionError("Ich finde kein Audio-Ausgabegerät") from e

    def get_volume(self) -> int:
        return round(self._endpoint().GetMasterVolumeLevelScalar() * 100)

    def set_volume(self, percent: int) -> None:
        self._endpoint().SetMasterVolumeLevelScalar(max(0, min(100, percent)) / 100, None)

    def set_mute(self, mute: bool) -> None:
        self._endpoint().SetMute(int(mute), None)
