# voicectl: Windows-PC per Sprache steuern

Taste halten, sprechen, loslassen. voicectl erkennt deutsche Befehle direkt auf deinem PC, ohne Cloud.
Das Mikrofon ist nur offen, solange du die Taste hältst oder das dauerhafte Zuhören eingeschaltet hast.

## Installieren

**Mit Installer:** Auf GitHub unter *Actions → voicectl → letzter Lauf → Artifacts* `voicectl-setup`
herunterladen und starten. Adminrechte sind nicht nötig. Der Installer ist nicht signiert, deshalb warnt
Windows SmartScreen beim ersten Start.

Manche Virenscanner stufen den unsignierten Installer allein wegen seiner Bauart als verdächtig ein (bei Defender
Namen mit der Endung `!ml`). Dann die Meldung **nicht** übergehen, sondern den nächsten Weg nehmen.

**Mit dem offiziellen Python, ohne eigene .exe:** In einer normalen PowerShell, nicht als Administrator:

```powershell
winget install --exact --id Python.Python.3.12 --source winget --scope user
$ziel = "$env:LOCALAPPDATA\Programs\Sprachsteuerung"
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv $ziel
& "$ziel\Scripts\python.exe" -m pip install "https://github.com/victorschuller105/qwen-mcp-server/archive/HEAD.zip#subdirectory=voicectl"
& "$ziel\Scripts\python.exe" -m voicectl --desktop-symbol
```

Danach liegt **Sprachsteuerung** auf dem Desktop. Zum Entfernen das Symbol und den Ordner `$ziel` löschen.

**Aus dem Quellcode** (Python 3.12, im Ordner `voicectl`):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e .            # mit NVIDIA-Karte: pip install -e .[cuda]
python -m voicectl
```

Beim ersten Start lädt voicectl einmalig das Sprachmodell (small etwa 0,5 GB, large-v3-turbo etwa 1,6 GB).
Danach braucht es kein Internet mehr.

| Dein PC | Einstellung |
|---|---|
| NVIDIA-Karte | Quellcode-Installation mit `[cuda]`, dann automatisch large-v3-turbo |
| AMD- oder Intel-Karte | Vulkan-Build von whisper.cpp besorgen, `asr.whispercpp_server` und `asr.whispercpp_model` setzen |
| Nur Prozessor | nichts, es läuft das Modell `small` |

Der fertige Installer enthält keine CUDA-Bibliotheken und rechnet auf dem Prozessor.

## Bedienen

**Ein- und ausschalten:** Doppelklick auf **Sprachsteuerung** auf dem Desktop. Noch ein Doppelklick schaltet
wieder aus. Beim Quellcode legt `python -m voicectl --desktop-symbol` das Symbol an.

**Punkt oben rechts:** grün = an, rot = hört zu, gelb = arbeitet, grau = pausiert oder lädt noch. Kein Punkt =
aus. Für oben links in der `settings.yaml` unter `output` eintragen: `dot_corner: top-left`.

**Befehls-Widget:** Zeigt alle Befehle mit Beispielen und den zuletzt verstandenen Satz. Mit der Maus
verschieben, mit „–“ einklappen, mit „✕“ schließen. „Hilfe“ holt es zurück, ebenso das Tray-Menü.

Fast jeder Befehl folgt demselben Muster: **Tätigkeit + Was**, zum Beispiel „öffne“ + „Chrome“. Höflichkeiten
wie „bitte“ oder „kannst du mal“ stören nicht.

**Ohne Taste halten:** **F12** schaltet das dauerhafte Zuhören ein, noch einmal F12 wieder aus. Solange der
Punkt rot ist, ist das Mikrofon offen und jeder Satz wird auf deinem PC geprüft. Nur klare Befehle werden
ausgeführt, andere Sätze ignoriert und nicht protokolliert. Fernseher, Musik mit Gesang oder andere Personen können trotzdem
einen Befehl auslösen. F12 erreicht andere Programme nicht mehr, eine andere Taste stellst du mit `toggle_key` ein.

**Rechte Strg-Taste gedrückt halten**, sprechen, loslassen. Das Symbol neben der Uhr zeigt den Zustand:
grau = aus, blau = bereit, rot = hört zu, gelb = arbeitet, grün = Diktat bereit.

| Befehl | Beispiele |
|---|---|
| Programme | „öffne Chrome“, „wechsle zu Word“, „schließe Spotify“ |
| Schreiben | „schreibe Grüße aus Köln“, „rückgängig“ |
| Diktat | „Diktat starten“, dann frei sprechen mit „Komma“, „Punkt“, „neue Zeile“, zuletzt „Diktat beenden“ |
| Rechnen | „rechne 38 minus 9“, „was ist 15 Prozent von 80“. Das Ergebnis liegt in der Zwischenablage. |
| Fenster | „Fenster links“, „maximiere“, „minimiere“, „schließe das Fenster“ |
| Ton und Musik | „lauter“, „Lautstärke 30 Prozent“, „stumm“, „Pause“, „nächstes Lied“ |
| Websites | „öffne DartCounter“, „geh auf YouTube“, „geh auf beispiel punkt de“ |
| Mehreres | „öffne Chrome und suche nach Wetter Hamburg“, „öffne Chrome und Spotify“ |
| Browser | „neuer Tab“, „zurück“, „suche nach Pizza in Hamburg“, „scroll runter“ |
| Klicken | „zeige Nummern“, dann „klick 7“. Ohne Nummern: „zeige Raster“, „Feld 5“, „klick“ |
| Neuer Name | „merke Krachkiste heißt Rekordbox“ |

**Eigene Websites** kommen in die `commands.yaml` (Tray-Menü → *Befehle und Apps öffnen*). Sie öffnen sich im
Standardbrowser. Gibt es ein installiertes Programm mit genau demselben Namen, geht das Programm vor:

```yaml
websites:
  mein verein: https://beispiel.de/termine
```

**Tempo:** Beim dauerhaften Zuhören wartet voicectl 0,6 Sekunden Sprechpause ab (`audio.free_end_silence_ms`).
Eindeutige, harmlose Befehle wie „öffne Chrome“ laufen schon früher los (`audio.early_silence_ms`). Das Widget zeigt
hinter dem letzten Satz, wie lange es vom letzten Wort bis zur Ausführung gedauert hat, im Protokoll steht es
aufgeteilt unter „Zeit:“. Beim Halten der Taste zählt die Zeit ab dem Loslassen.

„100 plus 19 Prozent“ ergibt 119, wie auf dem Taschenrechner.

## Sicherheit

- **Mit Rückfrage:** herunterfahren, neu starten, abmelden, löschen, absenden, Schaltflächen wie „Senden“.
  Antworte mit „bestätigen“ oder Enter. Nach 5 Sekunden bricht voicectl ab.
- **Nie per Sprache:** Kaufen, Bezahlen, Orders. In Programmen aus `policy.blocked_apps` und Fenstern aus
  `policy.blocked_titles` sendet voicectl keine Tasten, Texte oder Klicks. **Trage dort deine
  Trading-Programme ein**, die Liste enthält nur Beispiele.
- **DJ-Modus:** Ist Rekordbox im Vordergrund, gelten nur wenige harmlose Befehle.
- **Wechselt das Fenster** zwischen Sprechen und Ausführen, passiert nichts.
- **Audio** bleibt im Arbeitsspeicher. Das Protokoll enthält Transkript und Aktion, auch diktierten Text. Mit
  `logging.enabled: false` schaltest du es ab.

Grenzen: Fenster mit Adminrechten und die UAC-Abfrage lassen sich nicht bedienen. Beim Raster-Klick liest
voicectl die Beschriftung unter dem Zeiger. Liefert das Programm keine, entfällt die Kauf- und Sende-Prüfung.
Windows Sprachzugriff nicht gleichzeitig zuhören lassen.

## Deine Aussprache testen und lernen

`voicectl-cli.exe` liegt im Installationsordner `%LOCALAPPDATA%\Programs\voicectl`. Im Quellcode heißt es
stattdessen `python -m voicectl`.

**Testsätze einsprechen.** Nichts wird ausgeführt, am Ende steht deine Trefferquote mit Latenz:

```powershell
voicectl-cli --sprachtest
```

**Zahlen aufnehmen.** Sag 1 bis 180 der Reihe nach auf, mit einer kurzen Pause nach jeder Zahl. wav, mp3 und
m4a gehen:

```powershell
voicectl-cli --kalibrieren zahlen.m4a --von 1 --bis 180
voicectl-cli --kalibrieren zahlen.m4a --von 1 --bis 180 --speichern
```

Der Bericht nennt jede falsch verstandene Zahl. `--speichern` merkt sich eindeutige Hörfehler, etwa
„dreizen“ für 13. Verwechselt die Erkennung zwei echte Zahlen (16 statt 60), wird das nur gemeldet. Dann hilft
ein größeres Modell oder ein besseres Mikrofon.

**Simulierte Stimmen** (für Entwickler, `pip install piper-tts`): zwölf Stimmen, auch wütend, schläfrig,
betrunken und geflüstert, jeweils schnell, langsam, höher, tiefer, mit Rauschen und mit Musik.

```powershell
python -m voicectl.speechtest --synthetisch
```

## Anpassen

Tray-Menü → *Einstellungen öffnen* oder *Befehle und Apps öffnen*. Alle Werte sind dort erklärt, danach
voicectl neu starten. `voicectl-cli --text "öffne Chrome"` zeigt, wie ein Satz verstanden wird, ohne ihn
auszuführen.

Optional übersetzt ein lokales LLM freie Formulierungen (`llm.enabled: true`, braucht Ollama mit `qwen3:8b`).
Es darf nur harmlose Befehle auswählen.

## Entwickeln

```powershell
pip install -e .[dev,build]
pytest
pyinstaller --noconfirm packaging/voicectl.spec
iscc packaging\installer.iss
```

| Ordner | Aufgabe |
|---|---|
| `audio/`, `asr/` | Aufnahme, Sprachpausen, Spracherkennung |
| `nlu/` | Zahlwörter, Normalisierung, Router, LLM-Fallback |
| `policy/` | Risikostufen, Sperrlisten, DJ-Modus |
| `actions/` | Rechner, App-Index, Klicken, alle Befehle |
| `desktop/` | einzige Stelle mit Windows-Aufrufen |
| `ui/` | Tray, Overlay, Hotkey, Vorlesen |

Lizenzen: faster-whisper, Silero VAD, rapidfuzz, sounddevice, pycaw, comtypes und PyYAML stehen unter MIT,
Pillow unter MIT-CMU, pystray und pynput unter LGPL-3.0 (im one-folder-Build austauschbar), PyInstaller unter
GPL mit Ausnahme für gebaute Programme. Die optionalen CUDA-Pakete sind proprietär (NVIDIA).
