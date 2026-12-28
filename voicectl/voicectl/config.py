"""Konfiguration: mitgelieferte Standardwerte plus Nutzerdateien aus %APPDATA%."""

from __future__ import annotations

import os
import re
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

DEFAULTS = Path(__file__).parent / "config"


class ConfigError(Exception):
    pass


def user_dir() -> Path:
    base = os.environ.get("APPDATA") if sys.platform == "win32" else None
    return Path(base) / "voicectl" if base else Path.home() / ".config" / "voicectl"


def cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    return Path(base) / "voicectl" if base else Path.home() / ".cache" / "voicectl"


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as e:
        raise ConfigError(f"{path.name} enthält einen Fehler:\n{e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name}: erwartet werden Einträge der Form „name: wert“")
    return data


def _merge(base: dict, extra: dict, where: str) -> dict:
    out = deepcopy(base)
    for key, value in extra.items():
        if key not in out:
            raise ConfigError(f"Unbekannte Einstellung: {where}{key}")
        if isinstance(out[key], dict):
            if not isinstance(value, dict):
                raise ConfigError(f"{where}{key}: hier fehlen Untereinträge")
            out[key] = _merge(out[key], value, f"{where}{key}.")
        elif isinstance(out[key], bool) != isinstance(value, bool):
            raise ConfigError(f"{where}{key}: hier gehört true oder false hin")
        elif isinstance(out[key], (int, float)) and not isinstance(value, (int, float)):
            raise ConfigError(f"{where}{key}: hier gehört eine Zahl hin")
        elif isinstance(out[key], str) and not isinstance(value, str):
            raise ConfigError(f"{where}{key}: hier gehört ein Text hin")
        elif isinstance(out[key], list) and not isinstance(value, list):
            raise ConfigError(f"{where}{key}: hier gehört eine Liste hin, z. B. [a, b]")
        else:
            out[key] = value
    return out


def load_settings(directory: Path | None = None) -> dict[str, Any]:
    user = (directory or user_dir()) / "settings.yaml"
    return _merge(_read(DEFAULTS / "settings.yaml"), _read(user), "")


def load_commands(directory: Path | None = None) -> dict[str, Any]:
    """Apps und Befehle. Gelerntes liegt getrennt in aliases.yaml und corrections.yaml."""
    directory = directory or user_dir()
    data = _read(DEFAULTS / "commands.yaml")
    user = _read(directory / "commands.yaml")

    for key, app in (user.get("apps") or {}).items():
        app = app or {}
        old = data["apps"].setdefault(str(key), {"aliases": [str(key)]})
        aliases = [*old.get("aliases", []), *map(str, app.get("aliases") or [])]
        old.update(app)
        old["aliases"] = aliases

    sites = user.get("websites") or {}
    if not isinstance(sites, dict):
        raise ConfigError("commands.yaml: websites erwartet Einträge der Form „name: adresse“")
    # Eigene Websites zuerst, damit sie Vorrang haben. Kurzform: „name: adresse“
    own = {str(k): dict(v) if isinstance(v, dict) else {"url": v} for k, v in sites.items()}
    data["websites"] = {**own, **{k: {**v, **own.get(k, {})} for k, v in data["websites"].items()}}
    for key, site in data["websites"].items():
        url = str(site.get("url") or "").strip()
        if "://" not in url:
            url = f"https://{url}"
        if not re.fullmatch(r"https?://[^\s/:]+\.[^\s]+", url):
            raise ConfigError(f"commands.yaml: Bei der Website „{key}“ fehlt eine gültige Adresse (url)")
        site["url"] = url

    for command in user.get("commands") or []:
        if not isinstance(command, dict) or not command.get("intent") or not command.get("patterns"):
            raise ConfigError("commands.yaml: jeder Befehl braucht intent und patterns")
        # Eigene Muster zuerst, damit sie Vorrang haben.
        data["commands"].insert(0, command)

    data["learned"] = {str(k): str(v) for k, v in _read(directory / "aliases.yaml").items()}
    data["corrections"] = {str(k): str(v) for k, v in _read(directory / "corrections.yaml").items()}
    return data


def _add_entries(name: str, entries: dict[str, str], directory: Path | None) -> Path:
    path = (directory or user_dir()) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump({**_read(path), **entries}, allow_unicode=True)
    path.write_text(text, encoding="utf-8")
    return path


def save_alias(alias: str, app: str, directory: Path | None = None) -> Path:
    return _add_entries("aliases.yaml", {alias: app}, directory)


def save_corrections(entries: dict[str, str], directory: Path | None = None) -> Path:
    return _add_entries("corrections.yaml", entries, directory)


def ensure_user_file(name: str) -> Path:
    """Nutzerdatei zum Bearbeiten anlegen: die Vorlage komplett auskommentiert."""
    path = user_dir() / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        template = (DEFAULTS / name).read_text(encoding="utf-8")
        lines = [f"# {line}" if line.strip() else "" for line in template.splitlines()]
        path.write_text(
            "# Zum Ändern das „# “ am Zeilenanfang entfernen, auch bei der Überschrift darüber.\n\n"
            + "\n".join(lines) + "\n",
            encoding="utf-8",
        )
    return path
