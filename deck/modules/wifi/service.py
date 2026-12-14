"""WLAN-Scan über nmcli (ohne Root) oder iw (braucht Root), plus Demo."""

from __future__ import annotations

import asyncio
import math
import random
import re
import shutil

from ... import vendors
from ...tracking import Track

REF_RSSI_1M = -40  # Access Points senden deutlich stärker als BLE-Geräte


def band_of(freq: int | None, channel: str | None) -> str:
    if freq:
        if 2400 <= freq < 2500:
            return "2.4G"
        if 4900 <= freq < 5900:
            return "5G"
        if 5925 <= freq <= 7125:
            return "6G"
    try:
        ch = int(channel or "")
        return "2.4G" if 1 <= ch <= 14 else "5G" if 32 <= ch <= 177 else "?"
    except ValueError:
        return "?"


def parse_nmcli(text: str) -> list[dict]:
    nets = []
    for line in text.splitlines():
        parts = [p.replace("\\:", ":").replace("\\\\", "\\") for p in re.split(r"(?<!\\):", line)]
        if len(parts) < 6:
            continue
        bssid, ssid, chan, freq, signal, security = parts[:6]
        try:
            pct = int(signal)
        except ValueError:
            continue
        sec = security.upper()
        auth = "offen" if not sec.strip() or sec.strip() == "--" else "wep" if "WEP" in sec else "wpa"
        fm = re.search(r"\d+", freq)
        nets.append({
            "bssid": bssid.lower(), "ssid": ssid, "channel": chan,
            "freq": int(fm.group()) if fm else None,
            "signal": pct / 2 - 100,  # NetworkManager-Prozent → dBm (Näherung)
            "auth": auth, "security": security.strip() or "offen",
        })
    return nets


def parse_iw(text: str) -> list[dict]:
    nets, cur = [], None
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"^BSS ([0-9a-f:]{17})", line)
        if m:
            if cur:
                nets.append(cur)
            cur = {"bssid": m.group(1), "ssid": "", "signal": -100.0, "channel": "?",
                   "freq": None, "privacy": False, "modern": False}
            continue
        if cur is None:
            continue
        if line.startswith("signal:"):
            if m := re.search(r"(-?\d+(?:\.\d+)?) dBm", line):
                cur["signal"] = float(m.group(1))
        elif line.startswith("freq:"):
            if m := re.search(r"(\d+)", line):
                cur["freq"] = int(m.group(1))
        elif line.startswith("SSID:"):
            cur["ssid"] = line[5:].strip()
        elif "primary channel:" in line:
            cur["channel"] = line.split(":")[-1].strip()
        elif line.startswith("capability:") and "Privacy" in line:
            cur["privacy"] = True
        elif line.startswith(("RSN:", "WPA:")):
            cur["modern"] = True
    if cur:
        nets.append(cur)
    for n in nets:
        n["auth"] = "offen" if not n["privacy"] else "wpa" if n["modern"] else "wep"
        n["security"] = {"offen": "offen", "wep": "WEP", "wpa": "WPA/WPA2/WPA3"}[n["auth"]]
    return nets


class WifiService:
    def __init__(self, interface: str = "wlan0") -> None:
        self.interface = interface
        self.devices: dict[str, Track] = {}
        self.interval = 12.0
        self.fast = False  # schnellerer Scan während der Ortung
        self.paused = False
        self.error: str | None = None
        self.backend = ""
        self.last_scan = 0.0
        self._task: asyncio.Task | None = None

    @property
    def effective_interval(self) -> float:
        return 5.0 if self.fast else self.interval

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _loop(self) -> None:
        while True:
            if not self.paused:
                await self.scan_once()
            waited = 0.0
            while waited < self.effective_interval:
                await asyncio.sleep(0.5)
                waited += 0.5

    async def _run(self, *cmd: str) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        out, err = await asyncio.wait_for(proc.communicate(), 30)
        return proc.returncode or 0, (out or err).decode(errors="replace")

    async def _scan(self) -> list[dict]:
        if shutil.which("nmcli"):
            self.backend = "nmcli"
            code, out = await self._run(
                "nmcli", "-t", "-e", "yes", "-f", "BSSID,SSID,CHAN,FREQ,SIGNAL,SECURITY",
                "dev", "wifi", "list", "--rescan", "yes",
            )
            if code:  # Rescan evtl. nicht erlaubt → Cache von NetworkManager nehmen
                code, out = await self._run(
                    "nmcli", "-t", "-e", "yes", "-f", "BSSID,SSID,CHAN,FREQ,SIGNAL,SECURITY",
                    "dev", "wifi", "list",
                )
            if code:
                raise RuntimeError(out.strip()[:80])
            return parse_nmcli(out)
        if shutil.which("iw"):
            self.backend = "iw"
            code, out = await self._run("iw", "dev", self.interface, "scan")
            if code:
                raise RuntimeError(f"iw: {out.strip()[:60]} (braucht Root)")
            return parse_iw(out)
        raise RuntimeError("weder nmcli noch iw gefunden")

    async def scan_once(self) -> None:
        try:
            nets = await self._scan()
            self.error = None
        except Exception as exc:
            self.error = str(exc) or exc.__class__.__name__
            return
        self.last_scan = asyncio.get_running_loop().time()
        for n in nets:
            t = self.devices.get(n["bssid"])
            if t is None:
                t = self.devices[n["bssid"]] = Track(n["bssid"], ref_rssi_1m=REF_RSSI_1M)
            t.name = n["ssid"] or "<versteckt>"
            oui = vendors.lookup(n["bssid"])
            t.vendor = vendors.short(oui)
            t.info.update(auth=n["auth"], security=n["security"], channel=n["channel"],
                          freq=n["freq"], band=band_of(n["freq"], n["channel"]), oui=oui,
                          suspect=vendors.camera_reason(oui, n["ssid"]))
            t.update(n["signal"], alpha=0.5)  # wenige Messungen → weniger träge glätten

    def visible(self, max_age: float = 60.0) -> list[Track]:
        return [t for t in self.devices.values() if self.paused or t.age <= max_age]


class DemoWifiService(WifiService):
    _NETS = [
        ("FRITZ!Box 7590 XY", "wpa", 6, 2437), ("FRITZ!Box 7590 XY", "wpa", 44, 5220),
        ("Vodafone-A1B2", "wpa", 1, 2412), ("Telekom_FON", "offen", 11, 2462),
        ("<versteckt>", "wpa", 36, 5180), ("Opa-WLAN", "wep", 3, 2422),
        ("DIRECT-HP-Drucker", "wpa", 6, 2437), ("o2-WLAN42", "wpa", 100, 5500),
        ("ESP32-CAM_5AD0", "offen", 1, 2412),
    ]

    async def start(self) -> None:
        rnd = random.Random()
        self.backend = "demo"
        self.interval = 4.0
        self._sim = [
            {"bssid": ("a8:42:e3:" if "ESP32" in s else "3c:a6:2f:")
                      + ":".join(f"{rnd.randrange(256):02x}" for _ in range(3)), "ssid": s,
             "auth": a, "channel": str(c), "freq": f, "dist": rnd.uniform(2, 40)}
            for s, a, c, f in self._NETS
        ]
        await super().start()

    async def _scan(self) -> list[dict]:
        await asyncio.sleep(0.3)
        out = []
        for s in self._sim:
            s["dist"] = min(60.0, max(0.5, s["dist"] * math.exp(random.gauss(0, 0.08))))
            sig = REF_RSSI_1M - 25 * math.log10(s["dist"]) + random.gauss(0, 2)
            sec = {"offen": "offen", "wep": "WEP", "wpa": "WPA2"}[s["auth"]]
            out.append({**s, "signal": round(sig), "security": sec})
        return out
