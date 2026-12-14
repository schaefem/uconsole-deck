"""Kamera-Suche: Geräte IN einem WLAN über einen Adapter im Monitor-Modus sehen.

Der eigentliche Mitschnitt läuft im Root-Helfer `deck-sniff` (per sudo-Regel);
hier werden nur dessen JSON-Zeilen ausgewertet.
"""

from __future__ import annotations

import asyncio
import json
import math
import random

from ... import vendors
from ...monitor import HELPER, Phy
from ...tracking import Track

STREAM_KBIT = 100  # dauerhafter Upload ab hier = typisch für Videostream
REF_RSSI_1M = -40


def suspicion(t: Track) -> str | None:
    up = t.info.get("up_kbit", 0.0)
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
        self.ap_ssid: dict[str, str] = {}
        self.error: str | None = None
        self.running = False
        self.paused = False
        self.channel: int | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None

    async def start(self, channel: int, bssid: str = "") -> None:
        await self.stop()
        self.devices.clear()
        self.channel, self.error = channel, None
        if self.phy is None:
            self.error = "kein WLAN-Adapter mit Monitor-Modus gefunden"
            return
        cmd = ["sudo", "-n", str(HELPER), "--phy", self.phy.name, "--channel", str(channel)]
        if bssid:
            cmd += ["--bssid", bssid]
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
        except Exception as exc:
            self.error = str(exc)
            return
        self.running = True
        self._task = asyncio.create_task(self._read())

    async def _read(self) -> None:
        assert self._proc and self._proc.stdout
        while True:
            line = await self._proc.stdout.readline()
            if not line:
                break
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if "error" in data:
                self.error = data["error"]
                continue
            if not self.paused:
                self.apply(data)
        self.running = False
        if self._proc and self._proc.returncode not in (0, None) and not self.error:
            err = (await self._proc.stderr.read()).decode(errors="replace").strip()
            self.error = err[:120] or f"Helfer beendet (Code {self._proc.returncode})"

    def apply(self, data: dict) -> None:
        for ap in data.get("aps", []):
            if ap.get("ssid"):
                self.ap_ssid[ap["bssid"]] = ap["ssid"]
        for s in data.get("stations", []):
            t = self.devices.get(s["mac"])
            if t is None:
                oui = vendors.lookup(s["mac"])
                t = self.devices[s["mac"]] = Track(s["mac"], ref_rssi_1m=REF_RSSI_1M)
                t.vendor = vendors.short(oui) if oui else (
                    "Zufallsadresse" if vendors.is_random(s["mac"]) else "")
                t.info.update(oui=oui, vendor_reason=vendors.camera_reason(oui))
            t.info.update(
                bssid=s.get("bssid"), up=s["up"], down=s["down"], frames=s["frames"],
                up_kbit=s["up_rate"] * 8 / 1000, down_kbit=s["down_rate"] * 8 / 1000,
                probing=s.get("probing", False),
            )
            if s.get("rssi") is not None and s.get("age", 99) < 2:
                t.update(s["rssi"])
            elif t.count == 0:
                t.update(s["rssi"] if s.get("rssi") is not None else -95)
            t.info["suspect"] = suspicion(t)

    async def stop(self) -> None:
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), 5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        if self._task:
            self._task.cancel()
        self._proc, self._task, self.running = None, None, False

    def visible(self, max_age: float = 60.0) -> list[Track]:
        return [t for t in self.devices.values() if self.paused or t.age <= max_age]


class DemoCamService(CamService):
    """Simuliert ein WLAN mit Handy, Laptop, Fernseher – und einer ESP32-Kamera."""

    _SIM = [  # MAC-Präfix, Upload kbit/s, Download kbit/s
        ("a8:42:e3", 420, 6), ("3c:22:fb", 15, 180), ("d8:3a:dd", 2, 3),
        ("f4:f5:d8", 30, 1900), ("da:11:9e", 8, 40), ("24:0a:c4", 1, 1),
    ]

    async def start(self, channel: int, bssid: str = "") -> None:
        await self.stop()
        self.devices.clear()
        self.channel, self.error, self.running = channel, None, True
        rnd = random.Random()
        self._sim = [{"mac": p + ":" + ":".join(f"{rnd.randrange(256):02x}" for _ in range(3)),
                      "up": u, "down": d, "dist": rnd.uniform(1, 12), "tu": 0, "td": 0}
                     for p, u, d in self._SIM]
        self._task = asyncio.create_task(self._loop(bssid))

    async def _loop(self, bssid: str) -> None:
        while self.running:
            stations = []
            for s in self._sim:
                s["dist"] = min(25, max(0.4, s["dist"] * math.exp(random.gauss(0, 0.05))))
                up = max(0, random.gauss(s["up"], s["up"] * 0.15)) * 1000 / 8
                down = max(0, random.gauss(s["down"], s["down"] * 0.15)) * 1000 / 8
                s["tu"] += up
                s["td"] += down
                rssi = REF_RSSI_1M - 25 * math.log10(s["dist"]) + random.gauss(0, 2)
                stations.append({"mac": s["mac"], "bssid": bssid, "up": int(s["tu"]),
                                 "down": int(s["td"]), "frames": int(s["tu"] / 900),
                                 "rssi": round(rssi), "up_rate": up, "down_rate": down,
                                 "age": 0.2, "probing": False})
            if not self.paused:
                self.apply({"stations": stations, "aps": []})
            await asyncio.sleep(1)

    async def stop(self) -> None:
        self.running = False
        if self._task:
            self._task.cancel()
            self._task = None
