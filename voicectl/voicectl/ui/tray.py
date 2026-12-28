"""Tray-Symbol: grau = aus, blau = bereit, rot = hört zu, gelb = arbeitet, grün = Diktat bereit."""

from __future__ import annotations

COLORS = {"off": "#8a8a8a", "ready": "#4c8bf5", "dictation": "#34a853", "listening": "#e53935",
          "working": "#fbbc04"}
TITLES = {"off": "aus", "ready": "bereit", "dictation": "Diktat bereit", "listening": "hört zu",
          "working": "arbeitet"}


def image(state: str, size: int = 64):
    from PIL import Image, ImageDraw

    k = size / 64

    def at(*values):
        return tuple(v * k for v in values)

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse(at(2, 2, 62, 62), fill=COLORS[state])
    # Mikrofon
    draw.rounded_rectangle(at(25, 13, 39, 37), 7 * k, fill="white")
    draw.arc(at(18, 22, 46, 44), 0, 180, fill="white", width=round(4 * k))
    draw.line(at(32, 44, 32, 51), fill="white", width=round(4 * k))
    draw.line(at(24, 52, 40, 52), fill="white", width=round(4 * k))
    return img


class Tray:
    def __init__(self, app):
        import pystray
        from pystray import Menu
        from pystray import MenuItem as Item

        self.icon = pystray.Icon("voicectl", image("off"), "voicectl startet …", Menu(
            Item("Eingeschaltet", lambda: app.toggle_enabled(), checked=lambda _: app.enabled, default=True),
            Item("Dauerhaft zuhören", lambda: app.post("toggle"), checked=lambda _: app.free),
            Item("Diktat", lambda: app.toggle_dictation(), checked=lambda _: app.controller.dictation),
            Item("Befehle anzeigen", lambda: app.toggle_widget(), checked=lambda _: app.widget_visible()),
            Menu.SEPARATOR,
            Item("Einstellungen öffnen", lambda: app.open_file("settings.yaml")),
            Item("Befehle und Apps öffnen", lambda: app.open_file("commands.yaml")),
            Item("Protokoll öffnen", lambda: app.open_log()),
            Item("Apps neu laden", lambda: app.post("text", "Apps neu laden")),
            Item("Desktop-Symbol anlegen", lambda: app.create_shortcut()),
            Item("Mit Windows starten", lambda: app.toggle_autostart(), checked=lambda _: app.autostart()),
            Menu.SEPARATOR,
            Item("Beenden", lambda: app.quit()),
        ))

    def start(self) -> None:
        self.icon.run_detached()

    def set_state(self, state: str) -> None:
        self.icon.icon = image(state)
        self.icon.title = f"voicectl – {TITLES[state]}"

    def stop(self) -> None:
        self.icon.stop()
