"""App-Index, Hotkey, VAD, Konfiguration, whisper.cpp und Kalibrierung."""

import http.server
import json
import threading

import numpy as np
import pytest
import yaml

from voicectl import config
from voicectl.actions.apps import build_index
from voicectl.asr.whispercpp import WhisperCppEngine
from voicectl.audio.capture import Recorder, load_file, resample
from voicectl.audio.handsfree import utterances
from voicectl.audio.vad import FRAME, RATE, Endpointer, trim
from voicectl.calibrate import Heard, align, learnable, parse_heard, report
from voicectl.desktop import ActionError
from voicectl.speechtest import alter
from voicectl.ui.hotkey import HotkeyLogic


@pytest.mark.parametrize("spoken,name", [
    ("Chrome", "Google Chrome"), ("Google Crome", "Google Chrome"), ("Recordbox", "rekordbox"),
    ("Rekord Box", "rekordbox"), ("Rekobox", "rekordbox"), ("Word", "Word"), ("Spotifi", "Spotify"),
    ("Visual Studio Code", "Visual Studio Code"), ("Firefox", "firefox"),
])
def test_app_names(apps, spoken, name):
    assert apps.resolve(spoken).name == name


@pytest.mark.parametrize("spoken", ["Photoshop", "Visual Studio", "x", "Uninstall rekordbox 7"])
def test_unknown_or_ambiguous_apps(apps, spoken):
    if spoken == "Uninstall rekordbox 7":
        assert all("Uninstall" not in a.name for a in apps.installed)
        return
    with pytest.raises(ActionError):
        apps.resolve(spoken)


def test_index_merges_sources():
    apps = build_index([
        {"s": "lnk", "n": "Tool", "t": "a.lnk", "e": r"C:\t\tool.exe"}, {"s": "start", "n": "Tool", "t": "ID"},
        {"s": "start", "n": None, "t": None},
    ])
    assert len(apps) == 1 and apps[0].target == r"shell:AppsFolder\ID" and apps[0].exes == {"tool.exe"}


# Hotkey ---------------------------------------------------------------------------


@pytest.fixture
def keys():
    events, state = [], {"wait": False}
    logic = HotkeyLogic(0xA3, events.append, lambda: state["wait"])
    return logic, events, state


def test_hold_and_repeat(keys):
    logic, events, _ = keys
    for _ in range(5):
        assert logic.on_key(0xA3, True, False) is False
    logic.on_key(0xA3, False, False)
    assert events == ["press", "release"]


def test_toggle_keys_are_swallowed():
    logic = HotkeyLogic(0x14, lambda e: None, lambda: False)
    assert logic.on_key(0x14, True, False) and logic.on_key(0x14, False, False)


def test_toggle_key_fires_once_and_is_swallowed():
    events = []
    logic = HotkeyLogic(0xA3, events.append, lambda: False, 0x7B)
    for _ in range(3):  # Tastenwiederholung
        assert logic.on_key(0x7B, True, False)
    assert logic.on_key(0x7B, False, False)
    assert events == ["toggle"]
    logic.on_key(0x7B, True, False)
    assert events == ["toggle", "toggle"]
    assert not logic.on_key(0x7B, True, True) and len(events) == 2  # simulierte Tasten zählen nicht


class FakeMic:
    """Spielt Ton in 0,1-s-Stücken ab. 1 = Sprache, 0 = Stille."""

    def __init__(self, seconds):
        self.todo = [np.full(RATE // 10, v, np.float32) for v, s in seconds for _ in range(round(s * 10))]
        self.rec, self.open = Recorder(), False

    def start(self):
        self.open = True

    def stop(self):
        self.open = False

    def alive(self):
        return self.open

    def tick(self, n=1):
        for _ in range(n):
            if self.todo:
                self.rec._chunks.append(self.todo.pop(0))

    def __getattr__(self, name):
        return getattr(self.rec, name)


def _split(mic, busy=0, limit=30, silence=1200, early=0, final=False):
    """busy = so viele Ticks (0,1 s) dauert die Erkennung. Ergebnis: (Länge, Sprache, Zeit bis zum Text)."""
    starts, found = [], []

    def recognise(audio):
        mic.tick(busy)
        return f"{len(audio) / RATE} {float(audio.sum()) / RATE}", final

    def probabilities(audio):
        return np.array([audio[i:i + 512].mean() for i in range(0, len(audio), 512)])

    for heard in utterances(mic, lambda: bool(mic.todo), lambda speaking: mic.tick(),
                            lambda: Endpointer(silence, probabilities, early), lambda: limit,
                            lambda: starts.append(1), recognise):
        found.append((*map(float, heard.text.split()), heard.since_speech))
    assert len(starts) >= len(found) and not mic.open
    return found


def test_handsfree_splits_sentences():
    found = _split(FakeMic([(0, 20), (1, 1.5), (0, 3), (1, 0.8), (0, 3)]))
    assert [round(s, 1) for _, s, _ in found] == [1.5, 0.8]
    assert all(length < 4.5 for length, _, _ in found)  # lange Stille davor ist weg


def test_handsfree_keeps_speech_during_recognition():
    found = _split(FakeMic([(0, 1), (1, 1), (0, 1.5), (1, 1), (0, 9)]), busy=45)
    assert [round(s, 1) for _, s, _ in found] == [1.0, 1.0]


def test_handsfree_recognises_during_the_pause():
    sentence = [(0, 1), (1, 1), (0, 3)]
    slow, fast, final = (
        _split(FakeMic(sentence), busy=1, silence=600, early=350, final=f)[0][2] if f is not None
        else _split(FakeMic(sentence), silence=1200)[0][2] for f in (None, False, True))
    assert final < fast < slow
    assert 0.5 <= final <= 0.65 and 0.55 <= fast <= 0.75


def test_handsfree_continues_after_a_short_pause():
    """Weitergesprochen, während die Erkennung schon lief: ein Satz, auch wenn der Anfang ein Befehl ist."""
    found = _split(FakeMic([(0, 1), (1, 1), (0, 0.5), (1, 1), (0, 3)]), busy=4, silence=600, early=350, final=True)
    assert [round(s, 1) for _, s, _ in found] == [2.0]


@pytest.mark.parametrize("final", [True, False])
def test_handsfree_next_sentence_during_slow_recognition(final):
    found = _split(FakeMic([(0, 1), (1, 1), (0, 1), (1, 1), (0, 6)]), busy=25, silence=600, early=350, final=final)
    assert [round(s, 1) for _, s, _ in found] == [1.0, 1.0]


def test_handsfree_has_a_length_limit():
    found = _split(FakeMic([(1, 12), (0, 2)]), limit=5)
    assert len(found) >= 2 and max(length for length, _, _ in found) <= 5.2


def test_handsfree_microphone_unplugged():
    mic = FakeMic([(0, 5)])
    mic.alive = lambda: False
    with pytest.raises(ActionError):
        _split(mic)
    assert not mic.open


def test_shortcut_aborts_recording(keys):
    logic, events, _ = keys
    logic.on_key(0xA3, True, False)
    logic.on_key(ord("C"), True, False)
    assert events == ["press", "abort"]


def test_enter_belongs_to_voicectl_only_while_asking(keys):
    logic, events, state = keys
    assert logic.on_key(0x0D, True, False) is False
    state["wait"] = True
    assert logic.on_key(0x0D, True, False) is True
    state["wait"] = False
    assert logic.on_key(0x0D, True, False) is True  # Wiederholung darf nicht in die App
    assert logic.on_key(0x0D, False, False) is True
    assert logic.on_key(0x0D, True, False) is False
    assert events == ["confirm"]


def test_injected_keys_never_confirm(keys):
    logic, events, state = keys
    state["wait"] = True
    assert logic.on_key(0x0D, True, True) is False
    logic.on_key(0xA3, True, True)
    assert events == []


# Audio ------------------------------------------------------------------------------


def loud(audio):
    n = -(-len(audio) // FRAME)
    return np.array([np.abs(audio[i * FRAME: (i + 1) * FRAME]).max() for i in range(n)])


def test_trim():
    silence, speech = np.zeros(RATE), np.ones(RATE)
    out = trim(np.concatenate([silence, speech, silence]), loud)
    assert RATE < len(out) < 1.8 * RATE
    assert trim(silence, loud) is None


def test_endpointer_waits_for_speech_then_pause():
    end = Endpointer(1000, loud)
    silence, speech = np.zeros(RATE * 3), np.ones(RATE)
    assert not end.finished(silence)
    assert not end.finished(np.concatenate([silence, speech]))
    assert not end.finished(np.concatenate([silence, speech, np.zeros(RATE // 2)]))
    assert end.finished(np.concatenate([silence, speech, np.zeros(RATE * 11 // 10)]))


def test_real_vad_rejects_noise():
    rng = np.random.default_rng(0)
    for audio in (np.zeros(RATE), rng.standard_normal(RATE * 2) * 0.05, np.sin(np.arange(RATE * 2) / 10) * 0.3):
        assert trim(audio.astype(np.float32)) is None


def test_resample():
    t = np.arange(48000) / 48000
    out = resample(np.sin(2 * np.pi * 440 * t).astype(np.float32), 48000)
    assert len(out) == RATE and np.argmax(np.abs(np.fft.rfft(out))) == 440


@pytest.mark.parametrize("ending,codec", [("wav", "pcm_s16le"), ("mp3", "libmp3lame"), ("m4a", "aac")])
def test_load_recordings(tmp_path, ending, codec):
    """Stereo mit 44,1 kHz, wie es Handys und Windows aufnehmen."""
    av = pytest.importorskip("av")
    path = tmp_path / f"zahlen.{ending}"
    tone = np.sin(2 * np.pi * 440 * np.arange(44100 * 2) / 44100) * 0.5
    with av.open(str(path), "w") as out:
        stream = out.add_stream(codec, rate=44100, layout="stereo")
        pcm = (np.repeat(tone, 2) * 32767).astype(np.int16).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(pcm, format="s16", layout="stereo")
        frame.sample_rate = 44100
        fifo = av.AudioFifo()
        fifo.write(frame)
        for part in fifo.read_many(1024, partial=True):
            out.mux(stream.encode(part))
        out.mux(stream.encode(None))
    audio = load_file(path)
    assert abs(len(audio) - 2 * RATE) < RATE // 5
    assert abs(np.argmax(np.abs(np.fft.rfft(audio[:RATE]))) - 440) <= 1


def test_load_broken_file(tmp_path):
    (tmp_path / "x.m4a").write_bytes(b"kein Ton")
    with pytest.raises(ActionError):
        load_file(tmp_path / "x.m4a")


def test_alter_pitch():
    tone = np.sin(2 * np.pi * 200 * np.arange(RATE) / RATE)
    spectrum = np.abs(np.fft.rfft(alter(tone, 1.25, None, False, 0)[RATE // 4: RATE // 4 + 12000]))
    assert abs(np.argmax(spectrum) * RATE / 12000 - 250) < 3


# Konfiguration --------------------------------------------------------------------------


def test_user_settings_are_merged(tmp_path):
    (tmp_path / "settings.yaml").write_text("hotkey: f13\nasr:\n  beam_size: 5\n")
    s = config.load_settings(tmp_path)
    assert s["hotkey"] == "f13" and s["asr"]["beam_size"] == 5 and s["asr"]["model"] == "auto"


@pytest.mark.parametrize("text", ["hotkei: f13", "asr: turbo", "output:\n  tts: 1", "a: [", "- x",
                                  "audio:\n  end_silence_ms: lang", "policy:\n  blocked_apps: a.exe", "hotkey: 5"])
def test_bad_settings_explain_themselves(tmp_path, text):
    (tmp_path / "settings.yaml").write_text(text)
    with pytest.raises(config.ConfigError):
        config.load_settings(tmp_path)


def test_user_commands_are_added(tmp_path):
    (tmp_path / "commands.yaml").write_text(yaml.safe_dump({
        "apps": {"chrome": {"aliases": ["netz"]}, "ableton": {"aliases": ["live"]}},
        "commands": [{"intent": "media", "args": {"op": "next"}, "patterns": ["weiter"]}],
    }))
    data = config.load_commands(tmp_path)
    assert "netz" in data["apps"]["chrome"]["aliases"] and "browser" in data["apps"]["chrome"]["aliases"]
    assert data["apps"]["ableton"]["aliases"] == ["ableton", "live"]
    assert data["commands"][0]["patterns"] == ["weiter"]


def test_template_is_inert(monkeypatch, tmp_path):
    path = config.ensure_user_file("settings.yaml")
    assert config.load_settings(path.parent) == config.load_settings(tmp_path)


# whisper.cpp ------------------------------------------------------------------------------


def test_whispercpp_request(settings):
    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"], seen["body"] = self.path, self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"text": " Öffne\n Chrome. "}).encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings["asr"]["whispercpp_port"] = server.server_port
    engine = WhisperCppEngine(settings["asr"], ["Rekordbox"], start=False)
    assert engine.transcribe(np.zeros(RATE, np.float32)) == "Öffne Chrome."
    assert seen["path"] == "/inference" and b"RIFF" in seen["body"] and b"Rekordbox" in seen["body"]
    server.shutdown()


# Kalibrierung ----------------------------------------------------------------------------------


def test_parse_heard():
    assert parse_heard("Elf, zwölf. Dreizen, 14 fünfzehn") == [
        Heard("11", 11), Heard("12", 12), Heard("dreizen", None), Heard("14", 14), Heard("15", 15)]


def test_calibration_learns_only_safe_corrections():
    heard = [Heard(str(n), n) for n in range(1, 181)]
    heard[12] = Heard("dreizen", None)       # lernbar
    heard[59] = Heard("16", 16)              # echte Verwechslung, nur melden
    heard[99] = Heard("minus", None)         # Befehlswort, tabu
    del heard[149]                           # überhört
    pairs = align(list(range(1, 181)), heard)
    corrections = learnable(pairs)
    assert corrections == {"dreizen": "13"}
    text = report(pairs, corrections)
    assert "176 von 180" in text and "150: nicht gehört" in text and "60: verstanden als „16“" in text


def test_calibration_refuses_ambiguous_errors():
    heard = [Heard("1", 1), Heard("ähm so", None), Heard("3", 3), Heard("wach", None), Heard("5", 5),
             Heard("wach", None), Heard("7", 7)]
    assert learnable(align([1, 2, 3, 4, 5, 6, 7], heard)) == {}


def test_corrections_are_saved_and_loaded(tmp_path):
    config.save_corrections({"dreizen": "13"}, tmp_path)
    assert config.load_commands(tmp_path)["corrections"] == {"dreizen": "13"}
