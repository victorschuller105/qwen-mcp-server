# pyinstaller packaging/voicectl.spec  (im Ordner voicectl ausführen)
# Zwei Programme in einem Ordner: voicectl.exe (Tray) und voicectl-cli.exe (Konsole).
# One-folder, damit sich die LGPL-Bibliotheken pynput und pystray austauschen lassen.
import sys
from pathlib import Path
from importlib.util import find_spec

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

sys.path.insert(0, str(Path(SPECPATH).parent))
from voicectl.shortcut import write_icon

icon = str(write_icon(Path(SPECPATH).parent / "build" / "voicectl.ico"))

datas = collect_data_files("voicectl") + collect_data_files("faster_whisper")
binaries = collect_dynamic_libs("ctranslate2")
if find_spec("nvidia"):
    binaries += collect_dynamic_libs("nvidia")

a = Analysis(
    ["entry.py"],
    pathex=[".."],
    datas=datas,
    binaries=binaries,
    hiddenimports=["pynput.keyboard._win32", "pynput.mouse._win32", "pystray._win32", "comtypes.stream"],
    excludes=["torch", "matplotlib", "pytest", "piper"],
)
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, exclude_binaries=True, name="voicectl", console=False, icon=icon)
cli = EXE(pyz, a.scripts, exclude_binaries=True, name="voicectl-cli", console=True, icon=icon)
COLLECT(gui, cli, a.binaries, a.datas, name="voicectl")
