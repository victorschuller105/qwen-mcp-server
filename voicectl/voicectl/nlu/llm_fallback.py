"""Optionaler Fallback: lokales LLM über Ollama. Darf nur harmlose Werkzeuge auswählen.

Das LLM führt nichts aus. Es schlägt Intents vor, die dieselben Regeln durchlaufen wie jeder
gesprochene Befehl. Schreiben, Klicken, Löschen, Senden und Herunterfahren fehlen absichtlich.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from .router import Match

MAX_CALLS = 4

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# intent → (Beschreibung, {Parameter: erlaubte Werte oder Typ})
TOOLS: dict[str, tuple[str, dict[str, Any]]] = {
    "open_app": ("Programm öffnen oder nach vorne holen", {"app": str}),
    "calculate": ("Rechnung ausführen", {"expr": str}),
    "web_search": ("Im Internet suchen", {"text": str}),
    "volume": ("Lautstärke ändern", {"op": ["up", "down", "mute", "unmute"]}),
    "media": ("Musik steuern", {"op": ["play_pause", "next", "previous"]}),
    "scroll": ("Im Fenster scrollen", {"op": ["up", "down", "top", "bottom"]}),
}


def _schema() -> list[dict]:
    out = []
    for name, (description, params) in TOOLS.items():
        properties = {
            k: {"type": "string", **({"enum": v} if isinstance(v, list) else {})} for k, v in params.items()
        }
        out.append({"type": "function", "function": {
            "name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(params)},
        }})
    return out


def validate(calls: Any) -> list[Match]:
    """Nur bekannte Werkzeuge mit exakt passenden Parametern. Sonst wird alles verworfen."""
    if not isinstance(calls, list) or len(calls) > MAX_CALLS:
        return []
    out = []
    for call in calls:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict) or function.get("name") not in TOOLS:
            return []
        params, args = TOOLS[function["name"]][1], function.get("arguments")
        if not isinstance(args, dict) or set(args) != set(params):
            return []
        for key, allowed in params.items():
            value = args[key]
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                return []
            if isinstance(allowed, list) and value not in allowed:
                return []
        out.append(Match(function["name"], dict(args), source="llm"))
    return out


def ask(transcript: str, settings: dict) -> list[Match]:
    body = {
        "model": settings["model"], "stream": False, "think": False, "tools": _schema(),
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": (
                "Du steuerst einen Windows-PC. Übersetze den gesprochenen Befehl in Werkzeugaufrufe, in der "
                "genannten Reihenfolge. Passt kein Werkzeug sicher, rufe keines auf. Rate nicht.")},
            {"role": "user", "content": transcript},
        ],
    }
    request = urllib.request.Request(
        settings["url"].rstrip("/") + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with _opener.open(request, timeout=settings["timeout_s"]) as response:
        message = json.load(response).get("message") or {}
    return validate(message.get("tool_calls") or [])
