"""Die laufende Anwendung: Hauptthread = Overlay, Worker = Aufnahme, Erkennung, Aktionen."""

from __future__ import annotations

import contextlib
import logging
import logging.handlers
import os
import queue
import threading
import time

from . import autostart, shortcut
from .actions.apps import AppIndex
from .asr import create_engine
from .audio.capture import Recorder
from .audio.handsfree import utterances
from .audio.vad import Endpointer, trim
from .config import cache_dir, ensure_user_file, load_commands, load_settings
from .controller import Controller
from .desktop import ActionError, init_com
from .desktop.win32 import Win32Desktop, create_quit_event, wait_for_quit
from .ui.hotkey import Hotkey
from .ui.overlay import Overlay
from .ui.tray import Tray
from .ui.widget import StatusDot, Widget

log = logging.getLogger(__name__)
LOG_FILE = "voicectl.log"


def setup_logging(enabled: bool) -> None:
    """enabled steuert den Verlauf (Transkript und Aktion). Fehler werden immer notiert."""
    folder = cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        folder / LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.WARNING)
    logging.getLogger("voicectl").setLevel(logging.INFO)
    logging.getLogger("voicectl.history").disabled = not enabled


class VoiceApp:
    def __init__(self) -> None:
        self.settings = load_settings()
        self.commands = load_commands()
        setup_logging(self.settings["logging"]["enabled"])
        self.history_log = logging.getLogger("voicectl.history")
        self.enabled = True
        self.free = False  # dauerhaft zuhören
        self.events: queue.Queue = queue.Queue()
        output = self.settings["output"]
        self.overlay = Overlay(output["overlay"], output["overlay_seconds"])
        self.overlay.status = self._status
        self.overlay.show_widget = lambda visible: self.overlay.call(self.widget.show, visible)
        self.dot = StatusDot(self.overlay, output["dot_corner"]) if output["status_dot"] else None
        self.widget = Widget(
            self.overlay, self.settings["hotkey"], cache_dir() / "widget.json", output["widget_on_top"],
            self.settings["toggle_key"],
        )
        if not output["widget"]:
            self.widget.window.withdraw()
            self.widget.state["visible"] = False
        self.quit_event = create_quit_event()
        self.started = time.monotonic()
        self.desktop = Win32Desktop()
        self.apps = AppIndex(
            self.commands["apps"], self.commands["learned"], cache_dir() / "apps.json",
            self.settings["matching"]["fuzzy_threshold"],
        )
        self.controller = Controller(
            self.settings, self.commands, self.desktop, self.apps, self.overlay, history=self._history
        )
        self.recorder = Recorder(self.settings["audio"]["device"])
        self.hotkey = Hotkey(self.settings["hotkey"], self.post, lambda: self.controller.awaiting_confirmation,
                             self.settings["toggle_key"])
        self.tray = Tray(self)
        self.engine = None
        self.worker = threading.Thread(target=self._work, name="worker", daemon=True)

    # Von außen (Tray, Hook) --------------------------------------------------------

    def post(self, kind: str, value=None) -> None:
        if kind == "toggle":  # sofort, auch mitten in Aufnahme oder Erkennung
            if self.engine is None:
                return
            self.free = not self.free
            self.enabled = self.enabled or self.free
        self.events.put((kind, value))

    def toggle_enabled(self) -> None:
        self.enabled = not self.enabled
        self.free = False
        self._status("ready")

    def toggle_dictation(self) -> None:
        self.post("text", "Diktat beenden" if self.controller.dictation else "Diktat starten")

    @staticmethod
    def autostart() -> bool:
        return autostart.is_enabled()

    @staticmethod
    def toggle_autostart() -> None:
        autostart.set_enabled(not autostart.is_enabled())

    def open_file(self, name: str) -> None:
        os.startfile(ensure_user_file(name))

    def open_log(self) -> None:
        os.startfile(cache_dir() / LOG_FILE)

    def toggle_widget(self) -> None:
        self.overlay.show_widget(not self.widget.visible)

    def widget_visible(self) -> bool:
        return self.widget.visible

    def create_shortcut(self) -> None:
        try:
            self.overlay.toast(f"Auf dem Desktop liegt jetzt „{shortcut.create().stem}“", "ok")
        except ActionError as e:
            self.overlay.toast(str(e), "error")

    def quit(self) -> None:
        def goodbye():
            self.overlay.root.after(1200, self.overlay.root.quit)

        self.overlay.toast("Sprachsteuerung ist aus", "info", 5)
        self.overlay.call(goodbye)

    def _watch_desktop_icon(self) -> None:
        while True:
            wait_for_quit(self.quit_event)
            # Ungeduldiges Doppel-Doppelklicken beim Start soll nicht gleich wieder ausschalten
            if time.monotonic() - self.started > 4:
                self.quit()
                return

    def _history(self, transcript: str, action: str) -> None:
        self.overlay.call(self.widget.set_last, transcript)
        self.history_log.info("„%s“ → %s", transcript, action)

    def _status(self, state: str) -> None:
        if state == "ready":
            state = "off" if not self.enabled or self.engine is None else (
                "listening" if self.free else "dictation" if self.controller.dictation else "ready")
        self.tray.set_state(state)
        self.overlay.call(self.widget.set_state, state)
        if self.dot:
            self.overlay.call(self.dot.set_state, state)

    # Hauptthread ----------------------------------------------------------------------

    def run(self) -> None:
        self.tray.start()
        self.hotkey.start()
        self.worker.start()
        threading.Thread(target=self._watch_desktop_icon, name="desktop-icon", daemon=True).start()
        try:
            self.overlay.root.mainloop()
        finally:
            self.hotkey.stop()
            self.recorder.close()
            self.tray.stop()

    # Worker --------------------------------------------------------------------------------

    def _work(self) -> None:
        try:
            init_com()
            self._load()
        except Exception as e:
            log.exception("Start fehlgeschlagen")
            self.overlay.toast(f"Die Spracherkennung startet nicht:\n{e}", "error", 20)
            return
        while True:
            if self.free:
                try:
                    self._listen_free()
                except ActionError as e:
                    self.overlay.toast(str(e), "error")
                except Exception:
                    log.exception("Fehler beim Dauerzuhören")
                    self.overlay.toast("Unerwarteter Fehler. Ich höre nicht mehr dauerhaft zu.", "error")
                self.free = False
                self._status("ready")
            try:
                kind, value = self.events.get(timeout=0.1)
            except queue.Empty:
                self.controller.expire_confirmation()
                continue
            try:
                self._handle(kind, value)
            except ActionError as e:
                self.overlay.toast(str(e), "error")
            except Exception:
                log.exception("Fehler bei Ereignis %s", kind)
                self.overlay.toast("Unerwarteter Fehler. Details stehen im Protokoll.", "error")
            finally:
                self._status("ready")

    def _load(self) -> None:
        self.overlay.toast("voicectl startet, das Sprachmodell wird geladen …", "info", 600)
        threading.Thread(target=self._load_apps, name="apps", daemon=True).start()
        if self.settings["output"]["tts"]:
            from .ui.tts import Speaker

            self.controller.speak = Speaker()
        self.engine = create_engine(
            self.settings["asr"], self.apps.hotwords() + self.controller.sites.names()[:5],
            lambda text: self.overlay.toast(text, "info", 1800),
        )
        trim(self.recorder.audio())  # VAD-Modell vorladen
        while not self.events.empty():  # Tastendrücke während des Ladens verwerfen
            self.events.get_nowait()
        log.info("Bereit: %s", self.engine.description)
        self.overlay.toast(
            f"Bereit. „{self.settings['hotkey']}“ gedrückt halten und sprechen.\n{self.engine.description}", "ok"
        )
        self._status("ready")

    def _load_apps(self) -> None:
        try:
            log.info("%s Programme im Index", self.apps.load())
        except Exception:
            log.exception("App-Index fehlgeschlagen")
            self.overlay.toast("Die Programmliste ließ sich nicht laden. Sag „Apps neu laden“.", "error")

    def _handle(self, kind: str, value) -> None:
        if kind == "confirm":
            self.controller.confirm()
        elif kind == "cancel":
            self.controller.cancel()
        elif kind == "text":
            self.controller.handle(value)
        elif kind == "toggle" and not self.free:
            self.overlay.toast("Dauerhaftes Zuhören ist aus", "info")
        elif kind == "press" and self.enabled and self.hotkey.logic.held:
            self._listen()

    def _listen(self) -> None:
        window = self.desktop.foreground()
        self.controller.hold_confirmation()
        audio = self._record()
        if audio is None:
            self.overlay.hide_toast()
            self.controller.expire_confirmation(force=True)
            return
        self._status("working")
        released = time.monotonic()
        speech = trim(audio)
        text = self.engine.transcribe(speech, self.controller.dictation) if speech is not None else ""
        recognition = time.monotonic() - released
        self.overlay.hide_toast()
        if not text:
            self.overlay.toast("Ich habe nichts gehört", "info")
        started = time.monotonic()
        self.controller.handle(text, window)
        if text:
            self._timing(recognition, recognition, time.monotonic() - started)

    def _listen_free(self) -> None:
        """Bis zum nächsten Tastendruck jeden Satz prüfen und nur klare Befehle ausführen."""
        config, window = self.settings["audio"], None

        def new_endpoint() -> Endpointer:
            if self.controller.dictation:
                return Endpointer(config["dictation_end_silence_ms"])
            return Endpointer(config["free_end_silence_ms"], early_ms=config["early_silence_ms"])

        def limit() -> float:
            return config["dictation_max_duration_s" if self.controller.dictation else "max_duration_s"]

        def recognise(audio) -> tuple[str, bool]:
            self._status("working")
            speech = trim(audio)
            text = self.engine.transcribe(speech, self.controller.dictation) if speech is not None else ""
            self._status("ready")
            return text, bool(text) and self.controller.is_final(text)

        def idle(speaking: bool) -> None:
            try:
                kind, value = self.events.get(timeout=0.05 if speaking else 0.12)
            except queue.Empty:
                if not speaking:
                    self.controller.expire_confirmation()
                return
            if kind in ("confirm", "cancel", "text"):
                self._handle(kind, value)
                self._status("ready")

        def on_speech() -> None:
            nonlocal window
            window = self.desktop.foreground()
            self.controller.hold_confirmation()

        self._status("ready")
        self.overlay.toast("Ich höre dauerhaft zu. Sprich einfach, z. B. „öffne Chrome“.", "listen")
        with contextlib.closing(utterances(
            self.recorder, lambda: self.free and self.enabled, idle, new_endpoint, limit, on_speech, recognise,
        )) as parts:
            for heard in parts:
                text, started = heard.text, time.monotonic()
                if text and self.controller.ignores(text):  # nur anzeigen, nicht protokollieren
                    self.overlay.call(self.widget.set_last, text, False)
                    continue
                self.controller.handle(text, window)
                if text:
                    self._timing(heard.since_speech, heard.recognition, time.monotonic() - started)
                self._status("ready")
        self.controller.expire_confirmation(force=True)  # beim Ausschalten bleibt keine Frage offen

    def _timing(self, since_speech: float, recognition: float, action: float) -> None:
        """since_speech = vom letzten Wort bis zum fertigen Text, enthält Sprechpause und Erkennung."""
        total = since_speech + action
        log.info("Zeit: %.0f ms ab dem letzten Wort (Erkennung %.0f ms, Ausführung %.0f ms)",
                 total * 1000, recognition * 1000, action * 1000)
        self.overlay.call(self.widget.set_time, total)

    def _record(self):
        """Bis Taste losgelassen, Sprechpause oder Höchstdauer. None = verworfen."""
        config, dictation = self.settings["audio"], self.controller.dictation
        prefix = "dictation_" if dictation else ""
        endpoint = Endpointer(config[f"{prefix}end_silence_ms"])
        limit = config[f"{prefix}max_duration_s"]
        self.recorder.start()
        started = time.monotonic()
        self._status("listening")
        self.overlay.toast("Ich höre zu …", "listen", limit)
        next_check, aborted = started + 0.5, False
        try:
            while self.hotkey.logic.held and time.monotonic() - started < limit:
                try:
                    kind, _ = self.events.get(timeout=0.03)
                    aborted = kind in ("abort", "cancel")
                    if kind in ("abort", "cancel", "release"):
                        break
                except queue.Empty:
                    pass
                if time.monotonic() >= next_check:
                    if endpoint.finished(self.recorder.audio()):
                        break
                    next_check = time.monotonic() + 0.2
            if not aborted:
                time.sleep(0.12)  # die letzte Silbe steckt noch im Puffer
        finally:
            audio = self.recorder.stop()
        too_short = (time.monotonic() - started) * 1000 < config["min_duration_ms"] + 120
        return None if aborted or too_short else audio


