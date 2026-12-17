"""Erweiterte Hersteller-Infos zu einer MAC.

Zwei Stufen:
  * local_lines()  – sofort, komplett offline (eigene OUI-Datenbank, Kamera-Heuristik)
  * online()       – optionale Live-Abfrage beim schlüsselfreien MAC-Lookup.
                     Es wird NUR das OUI-Präfix (die ersten drei Bytes) gesendet,
                     nie die vollständige Geräte-MAC. Ergebnisse werden gecacht.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from . import vendors

# Schlüsselfreier Lookup; Abfrage ausschließlich mit OUI-Präfix.
_API = "https://api.maclookup.app/v2/macs/"
_CACHE = os.path.expanduser("~/.cache/deck/ouiinfo.json")
_UA = "uconsole-deck/1.0"

_COUNTRY = {
    "US": "USA", "CN": "China", "TW": "Taiwan", "DE": "Deutschland", "JP": "Japan",
    "KR": "Südkorea", "GB": "Großbritannien", "FR": "Frankreich", "NL": "Niederlande",
    "HK": "Hongkong", "CA": "Kanada", "IN": "Indien", "SE": "Schweden", "FI": "Finnland",
    "IT": "Italien", "ES": "Spanien", "CH": "Schweiz", "AT": "Österreich", "VN": "Vietnam",
}
_BLOCK = {
    "MA-L": "global eindeutig (MA-L, 16,8 Mio. Adressen)",
    "MA-M": "mittlerer Block (MA-M, ~1 Mio. Adressen)",
    "MA-S": "kleiner Block (MA-S, 4096 Adressen)",
    "CID":  "Firmen-Kennung (CID, nicht eindeutig)",
}

_mem: dict[str, dict] = {}


def oui_prefix(mac: str) -> str:
    """'A8:42:E3:11:22:33' -> 'A8:42:E3' (nur die ersten drei Bytes)."""
    hexs = re.sub(r"[^0-9A-Fa-f]", "", mac).upper()[:6]
    return ":".join(hexs[i : i + 2] for i in range(0, len(hexs), 2))


def local_lines(mac: str, vendor_full: str = "") -> list[str]:
    """Sofort verfügbare Zeilen (Rich-Markup) rein aus lokalen Daten."""
    if vendors.is_random(mac):
        return [
            "[b]Hersteller[/]  Zufalls-/Privatadresse",
            "[#7A4A12]Das Gerät verschleiert seine MAC – kein öffentlicher Hersteller ablesbar.[/]",
        ]
    name = vendors.lookup(mac) or vendor_full  # voller OUI-Name bevorzugt
    lines = [f"[b]Hersteller[/]  {name or 'unbekannt'}"]
    reason = vendors.camera_reason(name, name)
    if reason:
        lines.append(f"[#FFC24D]Typ[/]  ⚠ {reason}")
    lines.append(f"[#7A4A12]OUI[/]  {oui_prefix(mac)}")
    return lines


def _load_cache() -> dict:
    if not _mem:
        try:
            with open(_CACHE, encoding="utf-8") as f:
                _mem.update(json.load(f))
        except (OSError, ValueError):
            pass
    return _mem


def _save_cache() -> None:
    try:
        os.makedirs(os.path.dirname(_CACHE), exist_ok=True)
        with open(_CACHE, "w", encoding="utf-8") as f:
            json.dump(_mem, f)
    except OSError:
        pass


def online(mac: str, timeout: float = 6.0) -> dict | None:
    """Live-Details zum OUI. dict bei Erfolg/Negativtreffer, None bei Netzfehler.

    Blockierend – im Aufrufer in einen Thread/Worker auslagern.
    """
    if vendors.is_random(mac):
        return {"found": False}
    key = re.sub(r"[^0-9A-Fa-f]", "", mac).upper()[:6]
    if len(key) < 6:
        return {"found": False}
    cache = _load_cache()
    if key in cache:
        return cache[key]
    req = urllib.request.Request(_API + oui_prefix(mac), headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return None  # offline o. Ä. – nicht cachen, später erneut versuchen
    info = {
        "found": bool(data.get("found")),
        "company": data.get("company") or "",
        "country": data.get("country") or "",
        "address": data.get("address") or "",
        "blockType": data.get("blockType") or "",
    }
    cache[key] = info
    _save_cache()
    return info


def online_lines(info: dict) -> list[str]:
    """Formatiert das online()-Ergebnis zu Rich-Markup-Zeilen."""
    if not info or not info.get("found"):
        return ["[#7A4A12]Keine weiteren Online-Angaben zu diesem Hersteller.[/]"]
    out: list[str] = []
    country = info.get("country") or ""
    if country:
        name = _COUNTRY.get(country, country)
        out.append(f"[#5CC8E0]Sitz[/]  {name}" + (f" ({country})" if name != country else ""))
    if info.get("address"):
        addr = " ".join(info["address"].split())
        out.append(f"[#5CC8E0]Adresse[/]  {addr[:70]}")
    bt = info.get("blockType") or ""
    if bt:
        out.append(f"[#5CC8E0]Block[/]  {_BLOCK.get(bt, bt)}")
    return out
