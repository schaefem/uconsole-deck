"""Client-Seite für das LAN-Check-Modul: Interface finden, Helfer aufrufen, auswerten.

Der eigentliche Mitschnitt läuft im Root-Helfer /usr/local/lib/uconsole-deck/deck-netid
(per sudo -n). Hier: Auswahl der kabelgebundenen Schnittstelle, schnelle Link-Info
ohne Root und Aufbereitung des JSON-Ergebnisses inkl. Hersteller-Zuordnung.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import vendors

HELPER = Path("/usr/local/lib/uconsole-deck/deck-netid")
_NET = Path("/sys/class/net")


@dataclass
class WiredIface:
    name: str
    mac: str = ""
    driver: str = ""
    carrier: bool = False
    speed: str = ""

    @property
    def label(self) -> str:
        bits = [self.name]
        if self.driver:
            bits.append(self.driver)
        bits.append("Kabel dran" if self.carrier else "kein Link")
        return f"{self.name} ({', '.join(bits[1:])})"


def _read(iface: str, path: str) -> str:
    try:
        return (_NET / iface / path).read_text().strip()
    except OSError:
        return ""


def find_interfaces() -> list[WiredIface]:
    """Alle kabelgebundenen Ethernet-Schnittstellen (keine WLAN-, Loopback-, Virtuellen)."""
    out: list[WiredIface] = []
    if not _NET.exists():
        return out
    for dev in sorted(_NET.iterdir()):
        name = dev.name
        if name == "lo" or (dev / "wireless").exists() or (dev / "phy80211").exists():
            continue
        if _read(name, "type") != "1":  # nur ARPHRD_ETHER
            continue
        # virtuelle (bridge, veth, docker, tun) überspringen: die haben kein device-Symlink
        if not (dev / "device").exists():
            continue
        speed = _read(name, "speed")
        driver = ""
        try:
            driver = (dev / "device" / "driver").resolve().name
        except OSError:
            pass
        out.append(WiredIface(
            name=name,
            mac=_read(name, "address"),
            driver=driver,
            carrier=_read(name, "carrier") == "1",
            speed=f"{speed} Mbit/s" if speed and speed != "-1" else "",
        ))
    # mit Kabel zuerst
    out.sort(key=lambda i: (not i.carrier, i.name))
    return out


def helper_ready() -> bool:
    return HELPER.exists()


async def run(iface: str, seconds: float = 35.0, sweep: bool = False) -> dict:
    """Ruft den Root-Helfer auf und gibt das ausgewertete Ergebnis zurück."""
    if not HELPER.exists():
        return {"error": f"Helfer fehlt ({HELPER}). install.sh erneut ausführen."}
    cmd = ["sudo", "-n", str(HELPER), iface, "--capture", str(int(seconds))]
    if sweep:
        cmd.append("--sweep")
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=seconds + 20)
    except asyncio.TimeoutError:
        return {"error": "Zeitüberschreitung beim Mitschnitt"}
    except OSError as exc:
        return {"error": f"Aufruf fehlgeschlagen: {exc}"}
    if proc.returncode != 0 and not out:
        msg = err.decode("utf-8", "replace").strip() or f"Rückgabecode {proc.returncode}"
        if "password" in msg.lower() or "sudo" in msg.lower():
            msg = "sudo-Regel fehlt – install.sh erneut ausführen"
        return {"error": msg}
    try:
        data = json.loads(out.decode("utf-8", "replace"))
    except ValueError:
        return {"error": "Unerwartete Antwort des Helfers"}
    _enrich(data)
    return data


def _enrich(data: dict) -> None:
    """Hersteller zu MACs ergänzen (Hosts + mitredende Quell-MACs)."""
    for host in data.get("hosts", []):
        host["vendor"] = vendors.short(vendors.lookup(host.get("mac", "")))
    vend: list[str] = []
    for mac in data.get("src_macs", []):
        v = vendors.short(vendors.lookup(mac))
        if v and v not in vend:
            vend.append(v)
    data["src_vendors"] = vend


def label_suggestion(data: dict) -> str:
    """Kurzer Vorschlag für die Kabelbeschriftung aus LLDP/CDP."""
    nb = data.get("lldp") or data.get("cdp") or {}
    name = nb.get("name") or nb.get("chassis") or ""
    port = nb.get("port") or ""
    if name and port:
        return f"{name} · Port {port}"
    if name:
        return name
    hosts = data.get("hosts") or []
    if len(hosts) == 1:
        h = hosts[0]
        return f"{h.get('vendor') or h.get('mac')} ({h['ip']})"
    return ""


def demo_result() -> dict:
    """Beispielergebnis für den Demo-Modus (ohne Hardware)."""
    data = {
        "iface": "eth0",
        "link": {"carrier": True, "operstate": "up", "speed": "100 Mbit/s",
                 "duplex": "full", "mac": "00:1a:2b:3c:4d:5e"},
        "lldp": {"chassis": "aa:bb:cc:dd:ee:ff", "port": "Gi1/0/14",
                 "port_desc": "Uplink Rack B", "name": "sw-serverraum-01",
                 "mgmt_ip": "192.168.10.2", "vlan": 10},
        "cdp": None,
        "stp_root": "aa:bb:cc:dd:ee:ff",
        "hosts": [
            {"ip": "192.168.10.2", "mac": "aa:bb:cc:dd:ee:ff", "src": "arp"},
            {"ip": "192.168.10.40", "mac": "a8:42:e3:11:22:33", "src": "sweep"},
            {"ip": "192.168.10.55", "mac": "bc:ad:28:00:00:01", "src": "sweep"},
        ],
        "names": ["nas-eg1", "drucker-og"],
        "src_macs": ["aa:bb:cc:dd:ee:ff", "a8:42:e3:11:22:33"],
        "own_ip": "192.168.10.77",
    }
    _enrich(data)
    return data
