"""Start: voicectl            Tray-App
        voicectl --umschalten        starten oder, wenn es läuft, beenden (Desktop-Symbol)
        voicectl --desktop-symbol    dieses Symbol anlegen
        voicectl --text "…"  Befehl nur auswerten, nichts ausführen
        voicectl --check     Installation prüfen (Bericht als JSON)
        voicectl --sprachtest         Testsätze einsprechen, siehe speechtest.py
        voicectl --kalibrieren DATEI  eigene Zahlenaufnahme auswerten, siehe calibrate.py"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .config import ConfigError, load_commands, load_settings


def explain(text: str) -> dict:
    """Was würde passieren? Führt nichts aus."""
    from .actions.calc import CalcError, calculate
    from .actions.sites import Sites
    from .nlu.router import Router
    from .policy.guard import effective_risk

    commands = load_commands()
    sites = Sites(commands["websites"], {})
    steps = Router(commands["commands"], commands["corrections"]).plan(text, lambda name: bool(sites.find(name)))
    if not steps:
        return {"text": text, "intent": None}
    if len(steps) > 1:
        return {"text": text, "steps": [
            {"intent": m.intent, "slots": m.slots, "risk": effective_risk(m.intent, m.risk)} for m in steps]}
    match = steps[0]
    out = {"text": text, "intent": match.intent, "slots": match.slots,
           "risk": effective_risk(match.intent, match.risk), "score": round(match.score)}
    if match.intent == "calculate":
        try:
            out["result"] = str(calculate(match.slots["expr"]))
        except CalcError as e:
            out["error"] = str(e)
    return out


def check() -> dict:
    """Alles laden, was die App braucht, ohne Mikrofon und Modell-Download."""
    import ctranslate2
    import faster_whisper
    import numpy as np
    import pycaw.utils
    import sounddevice

    from .actions.apps import AppIndex
    from .audio.vad import trim
    from .desktop import uia
    from .desktop.win32 import Win32Desktop
    from .ui.hotkey import Hotkey
    from .ui.overlay import Overlay
    from .ui.tray import image

    settings, commands = load_settings(), load_commands()
    apps = AppIndex(commands["apps"], {}, Path(os.environ["TEMP"]) / "voicectl-check-apps.json")
    overlay = Overlay()
    overlay.root.update()
    overlay.root.destroy()
    image("ready")
    Hotkey(settings["hotkey"], lambda *a: None, lambda: False)
    uia._load()
    return {
        "ok": True,
        "apps": apps.load(force=True),
        "vad_silence_is_none": trim(np.zeros(16000, np.float32)) is None,
        "foreground": Win32Desktop().foreground().exe,
        "cuda_devices": ctranslate2.get_cuda_device_count(),
        "faster_whisper": faster_whisper.__version__,
        "microphones": sum(d["max_input_channels"] > 0 for d in sounddevice.query_devices()),
        "pycaw": bool(pycaw.utils.AudioUtilities),
        "calc": explain("rechne achtunddreißig minus neun").get("result"),
    }


def _message_box(text: str) -> None:
    import ctypes

    ctypes.WinDLL("user32").MessageBoxW(None, text, "voicectl", 0x40)


def main() -> int:
    # Als Fenster-EXE gibt es keine Konsole, manche Bibliotheken schreiben trotzdem hinein.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
        else:
            getattr(sys, name).reconfigure(encoding="utf-8")

    if sys.argv[1:2] == ["--sprachtest"]:
        from .speechtest import main as speechtest

        return speechtest(sys.argv[2:])
    if sys.argv[1:2] == ["--kalibrieren"]:
        from .calibrate import main as calibrate

        return calibrate(sys.argv[2:])

    parser = argparse.ArgumentParser(prog="voicectl", description="Windows-PC per Sprache steuern")
    parser.add_argument("--text", help="Befehl als Text auswerten, ohne ihn auszuführen")
    parser.add_argument("--check", metavar="DATEI", nargs="?", const="-", help="Installation prüfen")
    parser.add_argument("--umschalten", action="store_true", help="starten oder beenden")
    parser.add_argument("--desktop-symbol", action="store_true", help="Symbol auf dem Desktop anlegen")
    args = parser.parse_args()

    if args.text is not None:
        print(json.dumps(explain(args.text), ensure_ascii=False))
        return 0
    if sys.platform != "win32":
        print("Die App läuft nur unter Windows. Zum Ausprobieren: --text \"rechne 38-9\"", file=sys.stderr)
        return 2

    from .desktop.win32 import acquire_single_instance, enable_dpi_awareness, request_quit

    enable_dpi_awareness()
    if args.check:
        try:
            report = check()
        except Exception as e:
            import traceback

            report = {"ok": False, "error": repr(e), "trace": traceback.format_exc()}
        text = json.dumps(report, ensure_ascii=False, indent=2)
        print(text) if args.check == "-" else Path(args.check).write_text(text, encoding="utf-8")
        return 0 if report["ok"] else 1

    if args.desktop_symbol:
        from .shortcut import create

        print(create())
        return 0
    if args.umschalten and request_quit():
        return 0

    mutex = acquire_single_instance()
    if mutex is None:
        _message_box("voicectl läuft schon. Du findest es unten rechts neben der Uhr.")
        return 1
    try:
        from .app import VoiceApp

        app = VoiceApp()
    except (ConfigError, ValueError) as e:
        _message_box(str(e))
        return 1
    except Exception as e:  # ohne Konsole wäre die App sonst einfach nicht da
        import logging

        logging.getLogger("voicectl").exception("Start fehlgeschlagen")
        _message_box(f"voicectl konnte nicht starten:\n{e!r}")
        return 1
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
