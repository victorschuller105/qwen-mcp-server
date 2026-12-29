"""App-Index aus Startmenü, Store und Registry, Namenssuche und Start."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from rapidfuzz import fuzz

from ..desktop import ActionError
from ..nlu.normalize import compact

log = logging.getLogger(__name__)
MAX_AGE_S = 24 * 3600
_IGNORED = re.compile(r"uninstall|deinstall|readme|liesmich|\bhilfe\b|\bhelp\b|release notes|website", re.I)

# Ein Aufruf liefert alles: Startmenü/Store, Verknüpfungen samt Ziel und App Paths.
_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$out = @()
Get-StartApps | ForEach-Object { $out += @{ s = 'start'; n = $_.Name; t = $_.AppID } }
$shell = New-Object -ComObject WScript.Shell
foreach ($d in "$env:ProgramData", "$env:AppData") {
  Get-ChildItem "$d\Microsoft\Windows\Start Menu\Programs" -Recurse -Filter *.lnk | ForEach-Object {
    $out += @{ s = 'lnk'; n = $_.BaseName; t = $_.FullName; e = $shell.CreateShortcut($_.FullName).TargetPath }
  }
}
foreach ($h in 'HKCU:', 'HKLM:') {
  Get-ChildItem "$h\Software\Microsoft\Windows\CurrentVersion\App Paths" | ForEach-Object {
    $p = $_.GetValue('')
    if ($p) { $out += @{ s = 'path'; n = $_.PSChildName -replace '\.exe$', ''; t = $p.Trim('"'); e = $p.Trim('"') } }
  }
}
ConvertTo-Json -Compress -InputObject $out
"""


@dataclass
class App:
    name: str
    target: str = ""
    exes: set[str] = field(default_factory=set)
    aliases: list[str] = field(default_factory=list)


def scan_system() -> list[dict]:
    exe = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    done = subprocess.run(
        [exe, "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
        capture_output=True, timeout=90, creationflags=0x08000000,
    )
    data = json.loads(done.stdout.decode("utf-8", "replace") or "[]")
    return data if isinstance(data, list) else [data]


def build_index(entries: list[dict]) -> list[App]:
    apps: dict[str, App] = {}
    for source in ("start", "lnk", "path"):  # Reihenfolge = Vorrang beim Start
        for e in entries:
            name, target = str(e.get("n") or ""), str(e.get("t") or "")
            if e.get("s") != source or not name or not target or _IGNORED.search(name):
                continue
            app = apps.setdefault(compact(name), App(name))
            if not app.target:
                app.target = f"shell:AppsFolder\\{target}" if source == "start" else target
            path = str(e.get("e") or target)
            if path.lower().endswith(".exe"):
                app.exes.add(re.split(r"[\\/]", path)[-1].lower())
    apps.pop("", None)
    return list(apps.values())


def score(spoken: str, name: str) -> float:
    a, b = compact(spoken), compact(name)
    if not a or not b:
        return 0
    if a == b:
        return 100
    best = min(fuzz.ratio(a, b), 99.0)
    if len(a) >= 3:
        said, words = re.findall(r"\w+", spoken.lower()), re.findall(r"\w+", name.lower())
        extra = min(len(b) - len(a), 30) * 0.2
        if words[: len(said)] == said:
            best = max(best, 95 - extra)
        elif set(said) <= set(words):
            best = max(best, 90 - extra)
    return best


class AppIndex:
    def __init__(self, configured: dict, learned: dict[str, str], cache: Path, threshold: float = 85):
        self.configured = [
            App(
                str(c.get("name") or key),
                str(c.get("target") or ""),
                {str(c["exe"]).lower()} if c.get("exe") else set(),
                [str(key), *map(str, c.get("aliases") or [])],
            )
            for key, c in configured.items()
        ]
        self.learned = {compact(k): v for k, v in learned.items()}
        self.cache, self.threshold = cache, threshold
        self.installed: list[App] = []

    def load(self, force: bool = False) -> int:
        entries = None
        try:
            if not force and time.time() - self.cache.stat().st_mtime < MAX_AGE_S:
                entries = json.loads(self.cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if not entries:
            entries = scan_system()
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            self.cache.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
        self.installed = build_index(entries)
        return len(self.installed)

    def hotwords(self) -> list[str]:
        """App-Namen, auf die Whisper besonders achten soll."""
        return list(dict.fromkeys([a.aliases[1] if len(a.aliases) > 1 else a.name for a in self.configured]
                                  + list(self.learned.values())))[:40]

    def has(self, spoken: str) -> bool:
        """Gibt es ein Programm mit genau diesem Namen?"""
        name = compact(self.learned.get(compact(spoken), spoken))
        return any(name == compact(n) for a in [*self.configured, *self.installed] for n in [a.name, *a.aliases])

    def resolve(self, spoken: str) -> App:
        spoken = self.learned.get(compact(spoken), spoken)
        ranked: list[tuple[float, App]] = [
            (max(score_alias(spoken, x) for x in [a.name, *a.aliases]), a) for a in self.configured
        ]
        ranked += [(score(spoken, a.name), a) for a in self.installed]
        ranked.sort(key=lambda r: (-r[0], len(r[1].name)))  # stabil: Konfiguration zuerst
        if not ranked or ranked[0][0] < self.threshold:
            hint = f" Meintest du „{ranked[0][1].name}“?" if ranked and ranked[0][0] >= 65 else ""
            raise ActionError(f"Ich finde kein Programm „{spoken}“.{hint}")
        best_score, best = ranked[0]
        if best in self.configured:
            return self._complete(best)
        rivals = [a for s, a in ranked[1:] if best_score < 99 and best_score - s < 1 and a is not best]
        if rivals:
            raise ActionError(f"Meintest du „{best.name}“ oder „{rivals[0].name}“?")
        return best

    def _complete(self, app: App) -> App:
        """Konfigurierte App ohne Startziel mit dem installierten Eintrag verbinden."""
        if app.target:
            return app
        names = [app.name, *app.aliases]
        ranked = sorted(
            ((max(score(n, i.name) for n in names) + (5 if app.exes & i.exes else 0), i) for i in self.installed),
            key=lambda r: (-r[0], len(r[1].name)),
        )
        if ranked and ranked[0][0] >= self.threshold:
            found = ranked[0][1]
            return App(app.name, found.target, app.exes | found.exes, [*app.aliases, found.name])
        return app


def score_alias(spoken: str, alias: str) -> float:
    """Aliase sind vollständige Namen, deshalb ohne Teilwort-Bonus."""
    a, b = compact(spoken), compact(alias)
    return 100 if a and a == b else min(fuzz.ratio(a, b), 99.0)


def find_window(desktop, app: App):
    """Fenster einer laufenden App, zuerst über die EXE, sonst über den Titel."""
    windows = desktop.windows()
    for w in windows:
        if w.exe.lower() in app.exes:
            return w
    names = {compact(n) for n in [app.name, *app.aliases]}
    for w in windows:
        if compact(w.title) in names:
            return w
        if not app.exes and compact(re.split(r"\s[-–—]\s", w.title)[-1]) in names:
            return w
    return None


def open_app(desktop, app: App) -> str:
    window = find_window(desktop, app)
    if window:
        if not desktop.activate(window.handle):
            raise ActionError(f"{app.name} läuft schon, Windows lässt den Wechsel aber nicht zu")
        return f"{app.name} ist im Vordergrund"
    if not app.target:
        raise ActionError(f"{app.name} ist auf diesem PC nicht zu finden")
    desktop.open(app.target)
    return f"{app.name} wird geöffnet"
