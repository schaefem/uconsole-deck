"""Gemeinsames Datenmodell für alles, was per Signalstärke geortet wird (BLE, WLAN …)."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

DEFAULT_REF_RSSI_1M = -59  # typische Signalstärke in 1 m Abstand (BLE)
PATH_LOSS_N = 2.5  # 2 = Freifeld, 2.5–3.5 = Innenräume
ALPHA = 0.3  # Glättungsfaktor (EMA): kleiner = ruhiger, aber träger


@dataclass
class Track:
    address: str
    name: str = ""
    vendor: str = ""
    tx_power: int | None = None
    ref_rssi_1m: float = DEFAULT_REF_RSSI_1M
    rssi: float = -100.0  # geglättet
    raw_rssi: float = -100
    count: int = 0
    first_seen: float = field(default_factory=time.monotonic)
    last_seen: float = field(default_factory=time.monotonic)
    history: deque = field(default_factory=lambda: deque(maxlen=240))  # (t, rssi)
    info: dict = field(default_factory=dict)  # modulspezifische Zusatzdaten

    def update(self, rssi: float, alpha: float = ALPHA) -> None:
        now = time.monotonic()
        self.raw_rssi = rssi
        self.rssi = float(rssi) if self.count == 0 else self.rssi + alpha * (rssi - self.rssi)
        self.count += 1
        self.last_seen = now
        self.history.append((now, self.rssi))

    @property
    def age(self) -> float:
        return time.monotonic() - self.last_seen

    @property
    def label(self) -> str:
        if self.name:
            return self.name
        return f"[{self.vendor}-Gerät]" if self.vendor and not self.vendor.startswith("0x") else "(ohne Namen)"

    def distance_m(self) -> float:
        """Grobe Schätzung per Log-Distance-Pfadverlustmodell."""
        ref = self.tx_power - 41 if self.tx_power is not None else self.ref_rssi_1m
        return 10 ** ((ref - self.rssi) / (10 * PATH_LOSS_N))

    def trend(self, window: float = 3.0) -> float:
        """dB-Änderung gegenüber dem Wert vor `window` Sekunden (+ = wärmer)."""
        if len(self.history) < 2:
            return 0.0
        cutoff = self.history[-1][0] - window
        past = self.history[0][1]
        for t, value in self.history:
            if t >= cutoff:
                break
            past = value
        return self.rssi - past


class StableOrder:
    """Sortiert nur alle `interval` Sekunden neu – dazwischen bleibt die
    Reihenfolge fest, neue Einträge kommen ans Ende. Verhindert Springen."""

    def __init__(self, interval: float = 4.0) -> None:
        self.interval = interval
        self.order: list[str] = []
        self._last = 0.0
        self.descending = True

    def force(self) -> None:
        self._last = 0.0

    def apply(self, tracks: list[Track], key=None) -> list[Track]:
        now = time.monotonic()
        by_addr = {t.address: t for t in tracks}
        key = key or (lambda t: t.rssi)
        if now - self._last > self.interval or not self.order:
            self.order = [t.address for t in sorted(tracks, key=key, reverse=self.descending)]
            self._last = now
        else:
            self.order = [a for a in self.order if a in by_addr]
            self.order += [a for a in by_addr if a not in self.order]
        return [by_addr[a] for a in self.order]
