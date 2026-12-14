"""BLE-Scan-Dienst: echte Hardware (bleak/BlueZ) oder Demo-Simulation."""

from __future__ import annotations

import asyncio
import math
import random

from ... import vendors
from ...tracking import DEFAULT_REF_RSSI_1M, PATH_LOSS_N, Track
from .ident import VENDORS, category_from, fingerprint, tracker_type


class ScanService:
    def __init__(self) -> None:
        self.devices: dict[str, Track] = {}
        self._alias: dict[str, str] = {}  # neue (rotierte) Adresse → erste Adresse
        self.running = False
        self.paused = False
        self.error: str | None = None

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def pause(self) -> None:
        self.paused = True

    async def resume(self) -> None:
        self.paused = False

    def clear(self) -> None:
        self.devices.clear()
        self._alias.clear()

    def _on_adv(self, address, rssi, name, tx_power, manufacturer_data,
                addr_type=None, paired=False, category=None,
                service_uuids=None, service_data=None) -> None:
        manufacturer_data = manufacturer_data or {}
        canonical = self._alias.get(address, address)
        dev = self.devices.get(canonical)
        fp = fingerprint(manufacturer_data, service_uuids, name, tx_power)
        if dev is None:
            # Adresswechsel? Ein gerade verstummtes Gerät mit gleichen Merkmalen übernehmen
            rotating = addr_type == "random" or (addr_type is None and vendors.is_random(address))
            if fp and rotating:
                cands = [d for d in self.devices.values()
                         if d.info.get("fp") == fp and 2.5 <= d.age <= 30
                         and abs(d.rssi - rssi) <= 10]
                if len(cands) == 1:
                    dev = cands[0]
                    self._alias[address] = canonical = dev.address
                    dev.info.setdefault("macs", {dev.address}).add(address)
            if dev is None:
                dev = self.devices[address] = Track(address)
        dev.info["fp"] = fp
        dev.info["mac_now"] = address
        if name:  # einmal gelernten Namen behalten, auch wenn er mal fehlt
            dev.name = name
        if tx_power is not None:
            dev.tx_power = tx_power
        for mid in manufacturer_data:
            if mid in VENDORS:
                dev.vendor = VENDORS[mid]
                break
            dev.vendor = dev.vendor or f"0x{mid:04X}"
        if addr_type:
            dev.info["addr_type"] = addr_type
        dev.info["paired"] = bool(paired)
        if category:
            dev.info["category"] = category
        tr = tracker_type(manufacturer_data, service_data, service_uuids)
        if tr:
            dev.info["tracker"], dev.info["tracker_away"] = tr
        if "oui" not in dev.info:
            dev.info["oui"] = vendors.lookup(address)  # leer bei Zufallsadressen
        dev.info["suspect"] = vendors.camera_reason(dev.info["oui"] or dev.vendor, dev.name)
        dev.update(rssi)

    def visible(self, max_age: float = 30.0, named_only: bool = False) -> list[Track]:
        devs = [d for d in self.devices.values() if self.paused or d.age <= max_age]
        if named_only:
            devs = [d for d in devs if d.name]
        return devs

    async def probe(self, address: str, progress) -> dict:
        from .probe import probe_device

        return await probe_device(self, address, progress)


class BleakScanService(ScanService):
    """Echter Scan über BlueZ (D-Bus) mit bleak."""

    async def start(self) -> None:
        from bleak import BleakScanner

        self._scanner = BleakScanner(detection_callback=self._callback)
        await self.resume()

    async def resume(self) -> None:
        if self.running:
            self.paused = False
            return
        try:
            await self._scanner.start()
            self.running, self.paused, self.error = True, False, None
        except Exception as exc:  # z. B. Adapter aus, BlueZ fehlt, keine Rechte
            self.error = str(exc) or exc.__class__.__name__

    async def pause(self) -> None:
        self.paused = True
        if self.running:
            self.running = False
            try:
                await self._scanner.stop()
            except Exception:
                pass

    async def stop(self) -> None:
        await self.pause()

    def _callback(self, device, adv) -> None:
        addr_type, paired, appearance = None, False, None
        try:  # BlueZ-Eigenschaften, nicht in jeder bleak-Version vorhanden
            props = device.details.get("props", {})
            addr_type = props.get("AddressType")
            paired = bool(props.get("Paired") or props.get("Bonded"))
            appearance = props.get("Appearance")
        except Exception:
            pass
        self._on_adv(
            device.address,
            adv.rssi,
            adv.local_name or device.name or "",
            adv.tx_power,
            dict(adv.manufacturer_data),
            addr_type,
            paired,
            category_from(appearance, adv.service_uuids),
            list(adv.service_uuids or []),
            dict(adv.service_data or {}),
        )


class DemoScanService(ScanService):
    """Simulierte Geräte, die sich zufällig bewegen – zum Testen ohne Hardware.

    Enthält auch zwei Tracker und ein iPhone, das seine Adresse wechselt.
    """

    FMDN = "0000feaa-0000-1000-8000-00805f9b34fb"
    SMARTTAG = "0000fd5a-0000-1000-8000-00805f9b34fb"
    # Name, Herstellerdaten, Adresstyp, Kategorie, Service-Daten
    _PROFILES = [
        ("", {0x004C: bytes([0x10, 0x05, 0x01])}, "random", None, {}),
        ("Galaxy Buds2", {0x0075: bytes([0x42, 0x09])}, "random", None, {}),
        ("Mi Smart Band 7", {0x038F: b"\x01"}, "public", "Uhr", {}),
        ("Forerunner 255", {0x0087: b"\x02"}, "public", "Sportuhr", {}),
        ("ESP32-Sensor", {0x02E5: b"\x01"}, "public", "Umweltsensor", {}),
        ("WH-1000XM4", {0x012D: b"\x03"}, "public", None, {}),
        ("MX Master 3", {0x0006: b"\x01"}, "random", "Maus", {}),
        ("Pixel 8", {0x00E0: b"\x01"}, "random", "Telefon", {}),
        ("ESP32-CAM", {0x02E5: b"\x02"}, "public", None, {}),
        ("", {0x004C: bytes([0x12, 0x19, 0x10]) + bytes(25)}, "random", None, {}),  # AirTag, getrennt
        ("", {}, "random", None, {SMARTTAG: bytes(13)}),                          # SmartTag
    ]

    async def start(self) -> None:
        rnd = random.Random()
        self._sim = [
            {"addr": self._rand_addr(rnd), "name": n, "mfr": m, "typ": typ, "cat": cat,
             "sdata": sd, "dist": rnd.uniform(0.5, 15.0)}
            for n, m, typ, cat, sd in self._PROFILES
        ]
        self._sim[7]["paired"] = True
        self._sim[9]["dist"] = 1.2  # der "untergeschobene" AirTag bleibt in der Nähe
        self._t0 = asyncio.get_running_loop().time()
        self._rotated = False
        self.running = True
        self._task = asyncio.create_task(self._loop())

    @staticmethod
    def _rand_addr(rnd) -> str:
        return ":".join(f"{rnd.randrange(256) | (0xC0 if i == 0 else 0):02X}" for i in range(6))

    async def _loop(self) -> None:
        while self.running:
            now = asyncio.get_running_loop().time()
            if not self._rotated and now - self._t0 > 6:  # iPhone wechselt die Adresse
                self._sim[0]["addr"] = self._rand_addr(random.Random())
                self._sim[0]["pause"] = now + 3
                self._rotated = True
            if not self.paused:
                for s in self._sim:
                    if s.get("pause", 0) > now:
                        continue
                    s["dist"] = min(25.0, max(0.3, s["dist"] * math.exp(random.gauss(0, 0.04))))
                    if random.random() < 0.7:
                        rssi = DEFAULT_REF_RSSI_1M - 10 * PATH_LOSS_N * math.log10(s["dist"])
                        self._on_adv(s["addr"], int(rssi + random.gauss(0, 3)), s["name"], None,
                                     s["mfr"], s["typ"], s.get("paired", False), s["cat"],
                                     list(s["sdata"]), s["sdata"])
            await asyncio.sleep(0.2)

    async def stop(self) -> None:
        self.running = False
        task = getattr(self, "_task", None)
        if task:
            task.cancel()

    async def probe(self, address: str, progress) -> dict:
        from .probe import demo_result

        for phase in ("Verbinde …", "Prüfe Dienste …", "Lese Attribute …", "Pairing-Versuch …"):
            progress(phase)
            await asyncio.sleep(0.4)
        dev = self.devices.get(address)
        return demo_result(address, dev.label if dev else address)


def create_service(demo: bool = False) -> ScanService:
    return DemoScanService() if demo else BleakScanService()
