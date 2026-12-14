"""Synthetische Tricorder-Töne (reines Python, kein numpy nötig), Ausgabe per aplay.

Fehlt aplay, fällt alles still auf die Terminal-Glocke zurück.
"""

from __future__ import annotations

import array
import math
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

RATE = 22050
_DIR = Path(tempfile.gettempdir()) / "uconsole_deck_sounds"


def _chirp(dauer: float, f0: float, f1: float, warble: float = 45.0) -> list[float]:
    """Aufsteigender Sweep mit leicht verstimmten Obertönen und Warble."""
    n = int(RATE * dauer)
    out, phase = [], 0.0
    for i in range(n):
        t = i / RATE
        phase += 2 * math.pi * (f0 + (f1 - f0) * t / dauer) / RATE
        s = math.sin(phase) + 0.55 * math.sin(2.01 * phase) + 0.30 * math.sin(2.97 * phase)
        s *= 1.0 + 0.18 * math.sin(2 * math.pi * warble * t)
        s *= min(1.0, t * 220) * math.exp(-t * 17)
        out.append(s)
    return out


def _pause(dauer: float) -> list[float]:
    return [0.0] * int(RATE * dauer)


def _schreibe(pfad: Path, signal: list[float], lautstaerke: float = 0.6) -> None:
    spitze = max((abs(s) for s in signal), default=1.0) or 1.0
    daten = array.array("h", (int(s / spitze * 32767 * lautstaerke) for s in signal))
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(daten.tobytes())


class Sound:
    """Kleine Sound-Engine: ping (Sonar), lock (Ziel erfasst), alert."""

    def __init__(self, app=None) -> None:
        self.app = app
        self.enabled = True
        self.aplay = shutil.which("aplay")
        self.ready = False
        if self.aplay:
            try:
                self._erzeuge()
                self.ready = True
            except Exception:
                self.ready = False

    def _erzeuge(self) -> None:
        _DIR.mkdir(parents=True, exist_ok=True)
        c = _chirp(0.065, 780, 1950)
        _schreibe(_DIR / "ping.wav", c + _pause(0.022) + [s * 1.05 for s in c])
        g = _pause(0.018)
        lock = _chirp(0.055, 640, 1100) + g + _chirp(0.055, 900, 1500) + g + _chirp(0.13, 1200, 2300, 60)
        _schreibe(_DIR / "lock.wav", lock)
        _schreibe(_DIR / "alert.wav", _chirp(0.18, 1400, 500, 30))

    @property
    def status(self) -> str:
        if not self.enabled:
            return "aus"
        return "an" if self.ready else "an (nur Glocke – aplay fehlt)"

    def play(self, name: str) -> None:
        if not self.enabled:
            return
        if self.ready:
            try:
                subprocess.Popen(
                    [self.aplay, "-q", str(_DIR / f"{name}.wav")],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                return
            except Exception:
                pass
        if self.app is not None:
            self.app.bell()
