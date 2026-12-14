"""BLE-Scan-Dienst: echte Hardware (bleak/BlueZ) oder Demo-Simulation."""

from __future__ import annotations

import asyncio
import math
import random
import time
from collections import deque
from dataclasses import dataclass, field

# Bluetooth SIG Company Identifiers (Auswahl)
VENDORS = {
    0x004C: "Apple",
    0x0006: "Microsoft",
    0x0075: "Samsung",
    0x00E0: "Google",
    0x0087: "Garmin",
    0x0059: "Nordic",
    0x02E5: "Espressif",
    0x038F: "Xiaomi",
    0x012D: "Sony",
}

DEFAULT_REF_RSSI_1M = -59  # typische Signalstärke in 1 m Abstand
PATH_LOSS_N = 2.5  # 2 = Freifeld, 2.5–3.5 = Innenräume
ALPHA = 0.3  # Glättungsfaktor (EMA): kleiner = ruhiger, aber träger


@dataclass
class DeviceTrack:
    address: str
    name: str = ""
    vendor: str = ""
    tx_power: int | None = None
    rssi: float = -100.0  # geglättet
    raw_rssi: int = -100
    count: int = 0
    first_seen: float = field(default_factory=time.monotonic)
    last_seen: float = field(default_factory=time.monotonic)
    history: deque = field(default_factory=lambda: deque(maxlen=240))  # (t, rssi)

    def update(self, rssi: int) -> None:
        now = time.monotonic()
        self.raw_rssi = rssi
        self.rssi = float(rssi) if self.count == 0 else self.rssi + ALPHA * (rssi - self.rssi)
        self.count += 1
        self.last_seen = now
        self.history.append((now, self.rssi))

    @property
    def age(self) -> float:
        return time.monotonic() - self.last_seen

    @property
    def label(self) -> str:
        return self.name or "(ohne Namen)"

    def distance_m(self) -> float:
        """Grobe Schätzung per Log-Distance-Pfadverlustmodell."""
        ref = self.tx_power - 41 if self.tx_power is not None else DEFAULT_REF_RSSI_1M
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


class ScanService:
    def __init__(self) -> None:
        self.devices: dict[str, DeviceTrack] = {}
        self.running = False
        self.error: str | None = None

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    def clear(self) -> None:
        self.devices.clear()

    def _on_adv(self, address, rssi, name, tx_power, manufacturer_ids) -> None:
        dev = self.devices.get(address)
        if dev is None:
            dev = self.devices[address] = DeviceTrack(address)
        if name:
            dev.name = name
        if tx_power is not None:
            dev.tx_power = tx_power
        for mid in manufacturer_ids:
            if mid in VENDORS:
                dev.vendor = VENDORS[mid]
                break
            dev.vendor = dev.vendor or f"0x{mid:04X}"
        dev.update(rssi)

    def visible(self, max_age: float = 30.0, named_only: bool = False) -> list[DeviceTrack]:
        devs = [d for d in self.devices.values() if d.age <= max_age]
        if named_only:
            devs = [d for d in devs if d.name]
        return sorted(devs, key=lambda d: d.rssi, reverse=True)


class BleakScanService(ScanService):
    """Echter Scan über BlueZ (D-Bus) mit bleak."""

    async def start(self) -> None:
        from bleak import BleakScanner

        self._scanner = BleakScanner(detection_callback=self._callback)
        try:
            await self._scanner.start()
            self.running = True
        except Exception as exc:  # z. B. Adapter aus, BlueZ fehlt, keine Rechte
            self.error = str(exc) or exc.__class__.__name__

    def _callback(self, device, adv) -> None:
        self._on_adv(
            device.address,
            adv.rssi,
            adv.local_name or device.name or "",
            adv.tx_power,
            list(adv.manufacturer_data.keys()),
        )

    async def stop(self) -> None:
        if self.running:
            self.running = False
            try:
                await self._scanner.stop()
            except Exception:
                pass


class DemoScanService(ScanService):
    """Simulierte Geräte, die sich zufällig bewegen – zum Testen ohne Hardware."""

    _PROFILES = [
        ("", 0x004C), ("Galaxy Buds2", 0x0075), ("Mi Smart Band 7", 0x038F),
        ("Forerunner 255", 0x0087), ("ESP32-Sensor", 0x02E5), ("", 0x0006),
        ("WH-1000XM4", 0x012D), ("Pixel 8", 0x00E0),
    ]

    async def start(self) -> None:
        rnd = random.Random()
        self._sim = [
            {
                "addr": ":".join(f"{rnd.randrange(256):02X}" for _ in range(6)),
                "name": name, "mid": mid, "dist": rnd.uniform(0.5, 15.0),
            }
            for name, mid in self._PROFILES
        ]
        self.running = True
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        while self.running:
            for s in self._sim:
                s["dist"] = min(25.0, max(0.3, s["dist"] * math.exp(random.gauss(0, 0.04))))
                if random.random() < 0.7:
                    rssi = DEFAULT_REF_RSSI_1M - 10 * PATH_LOSS_N * math.log10(s["dist"])
                    self._on_adv(s["addr"], int(rssi + random.gauss(0, 3)), s["name"], None, [s["mid"]])
            await asyncio.sleep(0.2)

    async def stop(self) -> None:
        self.running = False
        task = getattr(self, "_task", None)
        if task:
            task.cancel()


def create_service(demo: bool = False) -> ScanService:
    return DemoScanService() if demo else BleakScanService()
