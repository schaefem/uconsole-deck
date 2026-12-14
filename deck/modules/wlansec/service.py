"""WLAN-Sicherheit: versteckte SSIDs aufdecken (passiv) und den WPA-Handshake des
EIGENEN Netzes mitschneiden, um die Passwortstärke offline zu prüfen.

Beides ist reines Zuhören über den Monitor-Modus-Helfer `deck-sniff`. Es wird
nichts gesendet; kein Deauth, keine Injection.
"""

from __future__ import annotations

import asyncio
import json
import random

from ...logbook import EXPORT_DIR
from ...monitor import HELPER, Phy


class RevealService:
    """Deckt versteckte SSIDs auf, indem es die Kanäle mit versteckten Netzen
    nacheinander belauscht und Anmelde-Rahmen auswertet (die den Namen enthalten)."""

    def __init__(self, phy: Phy | None) -> None:
        self.phy = phy
        self.ssids: dict[str, dict] = {}       # bssid -> {ssid, revealed}
        self.channels: list[int] = []
        self.error: str | None = None
        self.current: int | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None

    def set_channels(self, channels: list[int]) -> None:
        self.channels = sorted({c for c in channels if 1 <= c <= 196})

    async def start(self) -> None:
        if self.phy is None:
            self.error = "kein Monitor-Adapter"
            return
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        while True:
            if not self.channels:
                await asyncio.sleep(1)
                continue
            for ch in list(self.channels):
                self.current = ch
                await self._listen(ch, 5)

    async def _listen(self, channel: int, seconds: float) -> None:
        try:
            self._proc = await asyncio.create_subprocess_exec(
                "sudo", "-n", str(HELPER), "--phy", self.phy.name, "--channel", str(channel),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except Exception as exc:
            self.error = str(exc)
            await asyncio.sleep(2)
            return
        try:
            end = asyncio.get_running_loop().time() + seconds
            while asyncio.get_running_loop().time() < end:
                try:
                    line = await asyncio.wait_for(self._proc.stdout.readline(), 1)
                except asyncio.TimeoutError:
                    continue
                if not line:
                    break
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if "error" in data:
                    self.error = data["error"]
                for s in data.get("ssids", []):
                    cur = self.ssids.get(s["bssid"])
                    if s["ssid"] and (not cur or not cur["ssid"]):
                        self.ssids[s["bssid"]] = {"ssid": s["ssid"], "revealed": s["revealed"]}
        finally:
            await self._kill()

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
        if self._task:
            self._task.cancel()
        await self._kill()


class HandshakeService:
    """Schneidet den WPA-Handshake EINES Netzes mit, sobald sich dort ein Gerät anmeldet."""

    def __init__(self, phy: Phy | None, bssid: str, channel: int) -> None:
        self.phy = phy
        self.bssid = bssid
        self.channel = channel
        self.messages: list[int] = []
        self.done = False
        self.path = ""
        self.error: str | None = None
        self.running = False
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self.phy is None:
            self.error = "kein Monitor-Adapter"
            return
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                "sudo", "-n", str(HELPER), "--phy", self.phy.name, "--channel", str(self.channel),
                "--bssid", self.bssid, "--capture", self.bssid, "--export-dir", str(EXPORT_DIR),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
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
            hs = data.get("handshake")
            if hs:
                self.messages = hs["messages"]
                if hs["done"]:
                    self.done, self.path = True, hs["path"]
        self.running = False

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
        self.running = False


# ── Demo (ohne echte Hardware) ──

class DemoReveal(RevealService):
    async def start(self) -> None:
        self._task = asyncio.create_task(self._demo())

    async def _demo(self) -> None:
        await asyncio.sleep(3)
        self.current = 36
        # das versteckte Netz aus dem WLAN-Demo bekommt nach ein paar Sekunden einen Namen
        for bssid in list(getattr(self, "_targets", [])):
            self.ssids[bssid] = {"ssid": "FI-Backoffice", "revealed": True}

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()


class DemoHandshake(HandshakeService):
    async def start(self) -> None:
        self.running = True
        self._task = asyncio.create_task(self._demo())

    async def _demo(self) -> None:
        await asyncio.sleep(3)
        for seq in ([1], [1, 2], [1, 2, 3], [1, 2, 3, 4]):
            self.messages = seq
            await asyncio.sleep(1.2)
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = random.randrange(10000)
        self.path = str(EXPORT_DIR / f"handshake-{self.bssid.replace(':', '')}-demo{stamp}.pcap")
        try:
            (EXPORT_DIR / f"handshake-{self.bssid.replace(':', '')}-demo{stamp}.pcap").write_bytes(
                b"\xd4\xc3\xb2\xa1demo-capture")
        except OSError:
            pass
        self.done = True

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        self.running = False
