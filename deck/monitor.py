"""Erkennt WLAN-Adapter mit Monitor-Modus und den installierten Root-Helfer."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

HELPER = Path("/usr/local/lib/uconsole-deck/deck-sniff")


@dataclass
class Phy:
    name: str
    modes: list[str] = field(default_factory=list)
    interfaces: list[str] = field(default_factory=list)
    driver: str = ""

    @property
    def monitor(self) -> bool:
        return "monitor" in self.modes

    @property
    def label(self) -> str:
        ifs = ", ".join(self.interfaces) or "–"
        return f"{self.name} ({ifs}{', ' + self.driver if self.driver else ''})"


def _run(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return ""


def parse_iw_list(text: str) -> dict[str, Phy]:
    phys: dict[str, Phy] = {}
    cur: Phy | None = None
    in_modes = False
    for raw in text.splitlines():
        if m := re.match(r"^Wiphy (\S+)", raw):
            cur = phys.setdefault(m.group(1), Phy(m.group(1)))
            in_modes = False
            continue
        line = raw.strip()
        if cur is None:
            continue
        if line.startswith("Supported interface modes"):
            in_modes = True
            continue
        if in_modes:
            if line.startswith("* "):
                cur.modes.append(line[2:].strip())
            else:
                in_modes = False
    return phys


def parse_iw_dev(text: str, phys: dict[str, Phy]) -> None:
    cur = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("phy#"):
            cur = phys.setdefault("phy" + line[4:], Phy("phy" + line[4:]))
        elif line.startswith("Interface ") and cur:
            cur.interfaces.append(line.split()[1])


def adapters() -> list[Phy]:
    if not shutil.which("iw"):
        return []
    phys = parse_iw_list(_run("iw", "list"))
    parse_iw_dev(_run("iw", "dev"), phys)
    for p in phys.values():
        try:
            p.driver = Path(f"/sys/class/ieee80211/{p.name}/device/driver").resolve().name
        except OSError:
            pass
    return sorted(phys.values(), key=lambda p: p.name)


def monitor_adapter() -> Phy | None:
    """Bevorzugt einen Adapter mit Monitor-Modus, der nicht die aktive Verbindung trägt."""
    cands = [p for p in adapters() if p.monitor]
    if not cands:
        return None
    active = _run("nmcli", "-t", "-f", "DEVICE,STATE", "dev")
    connected = {ln.split(":")[0] for ln in active.splitlines() if ln.endswith(":verbunden")
                 or ln.endswith(":connected")}
    cands.sort(key=lambda p: any(i in connected for i in p.interfaces))
    return cands[0]


def helper_ready() -> bool:
    return HELPER.exists()
