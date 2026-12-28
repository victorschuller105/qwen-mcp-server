"""Desktop-Symbol, das voicectl ein- und ausschaltet. Der Installer legt dasselbe Symbol selbst an."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .config import cache_dir
from .desktop import ActionError

NAME = "Sprachsteuerung"
_SCRIPT = """
$ErrorActionPreference = 'Stop'
$path = Join-Path ([Environment]::GetFolderPath('Desktop')) "$env:VC_NAME.lnk"
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$link.TargetPath = $env:VC_TARGET
$link.Arguments = $env:VC_ARGS
$link.WorkingDirectory = $env:VC_DIR
$link.IconLocation = $env:VC_ICON
$link.Description = 'voicectl ein- und ausschalten'
$link.Save()
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Write-Output $path
"""


def write_icon(path: Path) -> Path:
    from .ui.tray import image

    path.parent.mkdir(parents=True, exist_ok=True)
    image("dictation", 256).save(path, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    return path


def create() -> Path:
    if getattr(sys, "frozen", False):
        target, args, icon = str(Path(sys.executable).with_name("voicectl.exe")), "--umschalten", None
    else:
        target, args = str(Path(sys.executable).with_name("pythonw.exe")), "-m voicectl --umschalten"
        icon = write_icon(cache_dir() / "voicectl.ico")
    values = {"VC_NAME": NAME, "VC_TARGET": target, "VC_ARGS": args, "VC_ICON": str(icon or target),
              "VC_DIR": str(Path(__file__).parents[1] if icon else Path(target).parent)}
    exe = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    done = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", _SCRIPT], capture_output=True,
                          timeout=60, env={**os.environ, **values}, creationflags=0x08000000)
    if done.returncode:
        raise ActionError("Das Desktop-Symbol ließ sich nicht anlegen")
    return Path(done.stdout.decode("utf-8").strip())
