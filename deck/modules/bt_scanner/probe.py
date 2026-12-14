"""Sicherheits-Test für EIN BLE-Gerät (nur für eigene Geräte gedacht).

Verbindet sich einmalig und prüft:
  - kommt eine Verbindung zustande?
  - lassen sich Daten OHNE Authentifizierung lesen? (Hauptwarnsignal)
  - welche Dienste/Attribute legt das Gerät offen?
  - läuft ein Pairing ohne Rückfrage durch (Just Works)?
Der Scan wird dafür pausiert; ein entstandener Bond wird am Ende entfernt.
"""

from __future__ import annotations

import asyncio
import time

from .ident import appearance_text, char_name, service_name, short_uuid

INFO_CHARS = [  # (UUID, Label, Typ)
    ("00002a00-0000-1000-8000-00805f9b34fb", "Gerätename", "str"),
    ("00002a01-0000-1000-8000-00805f9b34fb", "Kategorie", "appearance"),
    ("00002a29-0000-1000-8000-00805f9b34fb", "Hersteller", "str"),
    ("00002a24-0000-1000-8000-00805f9b34fb", "Modell", "str"),
    ("00002a26-0000-1000-8000-00805f9b34fb", "Firmware", "str"),
    ("00002a27-0000-1000-8000-00805f9b34fb", "Hardware", "str"),
]


def _flags(props) -> str:
    f = set()
    for p in props:
        if p == "read":
            f.add("R")
        elif p in ("write", "write-without-response"):
            f.add("W")
        elif p == "notify":
            f.add("N")
        elif p == "indicate":
            f.add("I")
    return "".join(c for c in "RWNI" if c in f)


def _empty_result(address: str, name: str) -> dict:
    return {
        "address": address, "name": name, "connected": False, "services": 0,
        "custom_services": 0, "readable_without_auth": False, "pairing": "nicht versucht",
        "error": None, "info": {}, "attributes": [],
    }


async def _inner(address: str, res: dict, progress) -> bool:
    from bleak import BleakClient

    paired = False
    async with BleakClient(address, timeout=15) as client:
        res["connected"] = client.is_connected
        progress("Verbunden – prüfe Dienste …")
        services = list(client.services)
        res["services"] = len(services)
        res["custom_services"] = sum(1 for s in services if service_name(s.uuid) is None)

        progress("Lese Geräte-Info …")
        for uuid, label, typ in INFO_CHARS:
            try:
                raw = await asyncio.wait_for(client.read_gatt_char(uuid), timeout=4)
                if typ == "appearance" and len(raw) >= 2:
                    res["info"][label] = appearance_text(int.from_bytes(raw[:2], "little"))
                elif typ == "str" and (txt := raw.decode("utf-8", "ignore").strip()):
                    res["info"][label] = txt
            except Exception:
                pass

        progress("Lese Attribute …")
        t0, nr = time.monotonic(), 0
        for service in services:
            svc = service_name(service.uuid) or "herstellerspez."
            for ch in service.characteristics:
                nr += 1
                entry = {"n": nr, "service": svc, "name": char_name(ch.uuid),
                         "uuid": short_uuid(ch.uuid), "flags": _flags(ch.properties),
                         "value": None, "status": "—"}
                if "read" in ch.properties:
                    if time.monotonic() - t0 < 15:
                        try:
                            raw = await asyncio.wait_for(client.read_gatt_char(ch), timeout=2.5)
                            entry["value"], entry["status"] = bytes(raw[:64]), "ok"
                            res["readable_without_auth"] = True
                        except asyncio.TimeoutError:
                            entry["status"] = "Timeout"
                        except Exception:
                            entry["status"] = "Auth nötig"
                    else:
                        entry["status"] = "übersprungen"
                res["attributes"].append(entry)

        progress("Pairing-Versuch …")
        try:
            if await asyncio.wait_for(client.pair(), timeout=10):
                paired = True
                res["pairing"] = "ohne Rückfrage (Just Works)"
            else:
                res["pairing"] = "abgelehnt"
        except asyncio.TimeoutError:
            res["pairing"] = "keine Reaktion (Timeout)"
        except Exception:
            res["pairing"] = "PIN/Bestätigung nötig"
    return paired


async def probe_device(service, address: str, progress) -> dict:
    from bleak import BleakClient

    dev = service.devices.get(address)
    res = _empty_result(address, dev.label if dev else address)
    await service.pause()  # BlueZ verträgt Scan + Verbinden schlecht gleichzeitig
    paired = False
    try:
        paired = await asyncio.wait_for(_inner(address, res, progress), timeout=35)
    except asyncio.TimeoutError:
        res["error"] = "Zeitüberschreitung beim Test"
    except Exception as exc:
        res["error"] = str(exc)[:80] or exc.__class__.__name__
    if paired:  # aufräumen: keinen Bond zurücklassen
        try:
            async with BleakClient(address, timeout=8) as c2:
                await c2.unpair()
        except Exception:
            pass
    await service.resume()
    return res


def demo_result(address: str, name: str) -> dict:
    res = _empty_result(address, name)
    res.update(connected=True, services=4, custom_services=1, readable_without_auth=True,
               pairing="ohne Rückfrage (Just Works)",
               info={"Kategorie": "Maus", "Hersteller": "DemoCorp", "Modell": "M-100",
                     "Firmware": "1.2.3"})
    rows = [
        ("Allg. Zugriff", "Gerätename", "2a00", "R", name.encode() or b"Demo", "ok"),
        ("Allg. Zugriff", "Appearance", "2a01", "R", b"\xc2\x03", "ok"),
        ("Geräte-Information", "Hersteller", "2a29", "R", b"DemoCorp", "ok"),
        ("Geräte-Information", "Firmware", "2a26", "R", b"1.2.3", "ok"),
        ("Batterie", "Batteriestand", "2a19", "RN", b"\x57", "ok"),
        ("HID – Eingabegerät", "HID-Report-Map", "2a4b", "R", None, "Auth nötig"),
        ("HID – Eingabegerät", "HID-Report", "2a4d", "RWN", None, "Auth nötig"),
        ("herstellerspez.", "8f0e2a1c…", "8f0e2a1c-…", "W", None, "—"),
    ]
    for i, (svc, nm, uuid, fl, val, st) in enumerate(rows, 1):
        res["attributes"].append({"n": i, "service": svc, "name": nm, "uuid": uuid,
                                  "flags": fl, "value": val, "status": st})
    return res
