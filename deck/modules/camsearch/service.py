"""Kamera-Suche: Geräte IN einem WLAN über einen Adapter im Monitor-Modus sehen.

Der Mitschnitt läuft im Root-Helfer `deck-sniff` (per sudo-Regel); hier werden
nur dessen JSON-Zeilen ausgewertet. Die Kanäle des gewählten Netzes werden
reihum belauscht (Kanal-Rotation), damit Geräte auf 2,4 und 5 GHz erscheinen.
Beim Orten wird auf den Kanal des Geräts festgehalten.
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import time

from ... import vendors
from ...monitor import HELPER, Phy
from ...tracking import Track

STREAM_KBIT = 100  # dauerhafter Upload ab hier = typisch für Videostream
REF_RSSI_1M = -40


def suspicion(t: Track) -> str | None:
    up = t.info.get("up_peak", t.info.get("up_kbit", 0.0))
    down = t.info.get("down_kbit", 0.0)
    reasons = []
    if t.info.get("vendor_reason"):
        reasons.append(t.info["vendor_reason"])
    if up >= STREAM_KBIT and up > 2 * max(down, 1):
        reasons.append(f"sendet dauerhaft {up:.0f} kbit/s (wie ein Videostream)")
    return " · ".join(reasons) or None


class CamService:
    def __init__(self, phy: Phy | None) -> None:
        self.phy = phy
        self.devices: dict[str, Track] = {}
        self.channels: list[int] = []          # Kanäle, die rotiert werden
        self.bssids: set[str] = set()           # Zellen des Netzes (Filter; leer = alle)
        self.current: int | None = None
        self.dwell = 6.0                        # Sekunden je Kanal
        self.error: str | None = None
        self.running = False
        self.paused = False
        self._locked: int | None = None         # beim Orten: fester Kanal
        self._gen = 0                           # bricht laufenden Mitschnitt bei Lock/Unlock
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None

    async def start(self, cells: list[dict]) -> None:
        """cells: Liste von {"channel": int, "bssid": str}. Leere bssid = kein Filter."""
        await self.stop()
        self.devices.clear()
        self.channels = sorted({c["channel"] for c in cells}) or [1]
        self.bssids = {c["bssid"] for c in cells if c.get("bssid")}
        self.current = self.channels[0]
        self.error = None
        if self.phy is None:
            self.error = "kein WLAN-Adapter mit Monitor-Modus gefunden"
            return
        self.running = True
        self._task = asyncio.create_task(self._supervise())

    def reconfigure(self, dwell: float | None = None) -> None:
        """Verweildauer ändern, ohne die gesammelten Geräte zu verlieren."""
        if dwell is not None:
            self.dwell = dwell
        self._gen += 1  # laufenden Helfer neu starten, Geräteliste bleibt

    def lock(self, channel: int) -> None:
        self._locked = channel
        self._gen += 1  # bricht den laufenden Helfer, Supervisor startet mit festem Kanal neu

    def unlock(self) -> None:
        if self._locked is not None:
            self._locked = None
            self._gen += 1

    @property
    def rotating(self) -> bool:
        return self._locked is None and len(self.channels) > 1

    async def _supervise(self) -> None:
        """Hält GENAU EINEN Helfer am Laufen; der Helfer hoppt die Kanäle intern.
        Neustart nur bei Lock/Unlock oder wenn der Helfer von selbst stirbt."""
        while self.running:
            if self.paused or not self.channels:
                await self._kill()
                await asyncio.sleep(0.3)
                continue
            gen = self._gen
            chans = [self._locked] if self._locked is not None else self.channels
            self.current = chans[0]
            try:
                self._proc = await asyncio.create_subprocess_exec(
                    "sudo", "-n", str(HELPER), "--phy", self.phy.name,
                    "--channels", ",".join(str(c) for c in chans), "--dwell", str(self.dwell),
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            except Exception as exc:
                self.error = str(exc)
                await asyncio.sleep(3)  # kein Dauer-Neustart bei Fehler
                continue
            try:
                await self._read(gen)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # nie die ganze App mitreißen
                self.error = str(exc)[:120]
            if self.running and self._gen == gen and not self.paused and not self.error:
                # Helfer von selbst gestorben → Grund aus stderr holen
                try:
                    err = (await asyncio.wait_for(self._proc.stderr.read(), 2)).decode(errors="replace")
                    if err.strip():
                        self.error = err.strip().splitlines()[-1][:120]
                except Exception:
                    pass
            await self._kill()
            if self.running and self._gen == gen and not self.paused:
                await asyncio.sleep(3)  # vor Neustart kurz warten, nie Dauerschleife

    async def _read(self, gen: int) -> None:
        assert self._proc and self._proc.stdout
        while self.running and not self.paused and self._gen == gen:
            try:
                line = await asyncio.wait_for(self._proc.stdout.readline(), 1.5)
            except asyncio.TimeoutError:
                if self._proc.returncode is not None:
                    break
                continue
            if not line:
                break
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if "error" in data:
                self.error = data["error"]
                continue
            self.current = data.get("channel", self.current)
            self.apply(data)

    def apply(self, data: dict, channel: int | None = None) -> None:
        now = time.time()
        for s in data.get("stations", []):
            if self.bssids and s.get("bssid") not in self.bssids:
                continue
            mac = s["mac"]
            t = self.devices.get(mac)
            if t is None:
                oui = vendors.lookup(mac)
                t = self.devices[mac] = Track(mac, ref_rssi_1m=REF_RSSI_1M)
                t.vendor = vendors.short(oui) if oui else (
                    "Zufallsadresse" if vendors.is_random(mac) else "")
                t.info.update(oui=oui, vendor_reason=vendors.camera_reason(oui), total=0)
            up_kbit = s["up_rate"] * 8 / 1000
            down_kbit = s["down_rate"] * 8 / 1000
            raw = s["up"] + s["down"]
            prev = t.info.get("_raw")
            if prev is not None:
                t.info["total"] += (raw - prev) if raw >= prev else raw  # Helfer-Neustart = Reset
            t.info["_raw"] = raw
            t.info.update(bssid=s.get("bssid"), up_kbit=up_kbit, down_kbit=down_kbit,
                          up_peak=max(t.info.get("up_peak", 0.0), up_kbit),
                          channel=s.get("chan") or channel or self.current, seen_at=now,
                          probing=s.get("probing", False))
            if s.get("rssi") is not None:
                t.update(s["rssi"])
            elif t.count == 0:
                t.update(-95)
            t.info["suspect"] = suspicion(t)

    async def _kill(self) -> None:
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), 5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None

    async def stop(self) -> None:
        self.running = False
        if self._task:
            self._task.cancel()
            self._task = None
        await self._kill()

    def visible(self, max_age: float = 90.0) -> list[Track]:
        return [t for t in self.devices.values() if self.paused or t.age <= max_age]


class DemoCamService(CamService):
    """Simuliert ein WLAN mit Handy, Laptop, Fernseher – und einer ESP32-Kamera –
    verteilt über die Kanäle des gewählten Netzes."""

    _SPECS = [  # MAC-Präfix, Upload kbit/s, Download kbit/s
        ("a8:42:e3", 420, 6), ("3c:22:fb", 15, 180), ("d8:3a:dd", 2, 3),
        ("f4:f5:d8", 30, 1900), ("da:11:9e", 8, 40), ("24:0a:c4", 1, 1),
    ]

    async def start(self, cells: list[dict]) -> None:
        await self.stop()
        self.devices.clear()
        self.channels = sorted({c["channel"] for c in cells}) or [6]
        self.bssids = {c["bssid"] for c in cells if c.get("bssid")}
        by_chan = {c["channel"]: c.get("bssid", "") for c in cells}
        self.current = self.channels[0]
        self.dwell = 4.0
        self.error = None
        rnd = random.Random()
        self._sim = []
        for i, (p, u, d) in enumerate(self._SPECS):
            ch = self.channels[i % len(self.channels)]
            self._sim.append({"mac": p + ":" + ":".join(f"{rnd.randrange(256):02x}" for _ in range(3)),
                              "bssid": by_chan.get(ch, ""), "up": u, "down": d, "ch": ch,
                              "dist": rnd.uniform(1, 12), "tu": 0, "td": 0})
        self.running = True
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        idx = 0
        while self.running:
            if self.paused or not self.channels:
                await asyncio.sleep(0.3)
                continue
            ch = self._locked if self._locked is not None else self.channels[idx % len(self.channels)]
            if self._locked is None:
                idx += 1
            self.current = ch
            gen = self._gen
            loop = asyncio.get_running_loop()
            end = loop.time() + self.dwell
            while self.running and not self.paused and self._gen == gen and loop.time() < end:
                stations = []
                for s in self._sim:
                    if s["ch"] != ch:
                        continue
                    s["dist"] = min(25.0, max(0.4, s["dist"] * math.exp(random.gauss(0, 0.05))))
                    up = max(0.0, random.gauss(s["up"], s["up"] * 0.15)) * 1000 / 8
                    down = max(0.0, random.gauss(s["down"], s["down"] * 0.15)) * 1000 / 8
                    s["tu"] += up
                    s["td"] += down
                    rssi = REF_RSSI_1M - 25 * math.log10(s["dist"]) + random.gauss(0, 2)
                    stations.append({"mac": s["mac"], "bssid": s["bssid"], "up": int(s["tu"]),
                                     "down": int(s["td"]), "frames": int(s["tu"] / 900),
                                     "rssi": round(rssi), "up_rate": up, "down_rate": down,
                                     "age": 0.2, "probing": False})
                self.apply({"stations": stations, "aps": []}, ch)
                await asyncio.sleep(1)

    async def stop(self) -> None:
        self.running = False
        if self._task:
            self._task.cancel()
            self._task = None
