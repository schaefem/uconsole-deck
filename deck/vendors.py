"""Offline-Herstellerabfrage per MAC-Präfix (OUI) und Kamera-Verdacht.

Die Datenbank (deck/data/oui.tsv.gz) stammt aus Wiresharks 'manuf'-Liste
(dieselbe Quelle wie das Wireshark-OUI-Lookup) und wird um aktuelle
IEEE-Zuordnungen ergänzt. Sie deckt 24-, 28- und 36-Bit-Blöcke ab und kommt
ohne Internetzugang aus.
"""

from __future__ import annotations

import gzip
import re
from functools import lru_cache
from pathlib import Path

_DB = Path(__file__).parent / "data" / "oui.tsv.gz"
_table: dict[str, str] | None = None

# Echte Kamera-Hersteller
CAMERA_VENDORS = [
    "hikvision", "dahua", "reolink", "ezviz", "imou", "wyze", "foscam", "uniview",
    "ring llc", "arlo", "immedia", "xiongmai", "anker",
]
# Chips/Plattformen, die sehr oft in billigen (versteckten) WLAN-Kameras stecken
CAMERA_CHIPS = [
    "espressif", "tuya", "beken", "ingenic", "anyka", "altobeam", "icomm", "goke",
    "fullhan", "sigmastar", "bilian", "fn-link",
]
_NAME_PATTERN = re.compile(
    r"(cam\b|camera|kamera|ipc|esp32|esp[-_]|hdwifi|v380|yoosee|lookcam|smartlife|tuya|mini.?dv)",
    re.IGNORECASE,
)

_SUFFIXES = re.compile(
    r"[,.]?\s*(co\.?,?\s*ltd\.?|corporation|corp\.?|inc\.?|incorporated|ltd\.?|limited|gmbh|"
    r"llc|s\.?a\.?|b\.?v\.?|ag|technology|technologies|electronics|international|holdings?)\b\.?",
    re.IGNORECASE,
)


def _load() -> dict[str, str]:
    global _table
    if _table is None:
        _table = {}
        try:
            with gzip.open(_DB, "rt", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("#"):
                        continue
                    prefix, _, name = line.rstrip("\n").partition("\t")
                    _table[prefix] = name
        except OSError:
            pass
    return _table


def is_random(mac: str) -> bool:
    """Lokal verwaltete (zufällige) Adresse – hat keinen echten Hersteller."""
    try:
        return bool(int(mac.replace(":", "").replace("-", "")[:2], 16) & 0x02)
    except ValueError:
        return False


@lru_cache(maxsize=4096)
def lookup(mac: str) -> str:
    """Voller Herstellername oder "" (unbekannt bzw. Zufallsadresse)."""
    hexs = re.sub(r"[^0-9A-Fa-f]", "", mac).upper()
    if len(hexs) < 6 or is_random(mac):
        return ""
    table = _load()
    for n in (9, 7, 6):  # MA-S, MA-M, MA-L – längster Treffer gewinnt
        if hexs[:n] in table:
            return table[hexs[:n]]
    return ""


def short(name: str, max_len: int = 18) -> str:
    """'Espressif Inc.' → 'Espressif', 'Hangzhou Hikvision Digital Technology Co.,Ltd.' → 'Hangzhou Hikvision'"""
    s = _SUFFIXES.sub("", name).strip(" ,.")
    words = s.split()
    s = " ".join(words[:2]) if len(" ".join(words[:2])) <= max_len else words[0] if words else ""
    return s[:max_len]


def camera_reason(vendor: str = "", name: str = "") -> str | None:
    """Begründung, warum das Gerät eine Kamera sein könnte – sonst None."""
    v = vendor.lower()
    if any(k in v for k in CAMERA_VENDORS):
        return f"Kamera-Hersteller ({short(vendor)})"
    if any(k in v for k in CAMERA_CHIPS):
        return f"IoT-Chip, oft in Kameras ({short(vendor)})"
    if name and _NAME_PATTERN.search(name):
        return "Name deutet auf Kamera hin"
    return None
