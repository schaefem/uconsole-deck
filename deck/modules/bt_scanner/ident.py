"""Identifikation von BLE-Geräten: Hersteller-IDs, GATT-Tabellen, Appearance."""

from __future__ import annotations

# Bluetooth SIG Company Identifiers (Auswahl, geprüft)
VENDORS = {
    0x004C: "Apple", 0x0006: "Microsoft", 0x0075: "Samsung", 0x00E0: "Google",
    0x0087: "Garmin", 0x0059: "Nordic", 0x02E5: "Espressif", 0x038F: "Xiaomi",
    0x012D: "Sony", 0x000D: "Texas Instr.", 0x009E: "Bose",
}

GATT_BASE = "-0000-1000-8000-00805f9b34fb"

SERVICES = {
    "1800": "Allg. Zugriff", "1801": "Allg. Attribute", "1802": "Sofort-Alarm",
    "1803": "Verbindungsverlust", "1804": "Sendeleistung", "1805": "Uhrzeit",
    "1808": "Glukosemessung", "180a": "Geräte-Information", "180d": "Herzfrequenz",
    "180e": "Phone Alert", "180f": "Batterie", "1810": "Blutdruck",
    "1811": "Benachrichtigungen", "1812": "HID – Eingabegerät", "1813": "Scan-Parameter",
    "1814": "Lauf-/Schrittsensor", "1816": "Trittfrequenz", "1818": "Leistungssensor (Rad)",
    "1819": "Standort & Navigation", "181a": "Umweltsensor", "181b": "Körperanalyse",
    "181c": "Nutzerdaten", "181d": "Waage", "181e": "Bond-Verwaltung",
    "1820": "IP-Unterstützung", "1822": "Pulsoximeter", "1826": "Fitnessgerät",
    "183a": "Insulinpumpe", "fd6f": "Kontaktverfolgung", "fe2c": "Google Fast Pair",
}

CHARS = {
    "2a00": "Gerätename", "2a01": "Appearance", "2a04": "Verbindungsparam.",
    "2a19": "Batteriestand", "2a23": "System-ID", "2a24": "Modellnummer",
    "2a25": "Seriennummer", "2a26": "Firmware", "2a27": "Hardware",
    "2a28": "Software", "2a29": "Hersteller", "2a50": "PnP-ID",
    "2a37": "Herzfrequenz", "2a38": "Sensorposition", "2a6d": "Luftdruck",
    "2a6e": "Temperatur", "2a6f": "Luftfeuchte", "2a4a": "HID-Info",
    "2a4b": "HID-Report-Map", "2a4d": "HID-Report", "2a4e": "HID-Steuerung",
    "2a5b": "CSC-Messung", "2a63": "Radleistung", "2aa6": "Adressauflösung",
}

APPEARANCE_EXACT = {
    0x03C1: "Tastatur", 0x03C2: "Maus", 0x03C3: "Joystick", 0x03C4: "Gamepad",
    0x03C5: "Grafiktablett", 0x03C6: "Kartenleser", 0x03C7: "Stift",
    0x03C8: "Barcode-Scanner", 0x00C1: "Sportuhr", 0x0341: "Herzfrequenz-Gurt",
    0x0381: "Blutdruck (Arm)", 0x0382: "Blutdruck (Handgelenk)",
}
APPEARANCE_CAT = {
    1: "Telefon", 2: "Computer", 3: "Uhr", 4: "Uhr", 5: "Display", 6: "Fernbedienung",
    7: "Brille", 8: "Tag", 9: "Schlüsselanh.", 10: "Media-Player", 11: "Scanner",
    12: "Thermometer", 13: "Herzfrequenz", 14: "Blutdruck", 15: "Eingabegerät",
    16: "Glukose", 17: "Schrittsensor", 18: "Fahrrad", 49: "Pulsoximeter",
    50: "Waage", 51: "Mobilität", 52: "Glukose", 61: "Insulinpumpe", 81: "Outdoor-Sport",
}
SERVICE_CAT = {
    "1812": "Eingabegerät", "180d": "Herzfrequenz", "1816": "Fahrrad",
    "1814": "Schrittsensor", "1818": "Rad-Power", "1822": "Pulsoximeter",
    "181d": "Waage", "1808": "Glukose", "1826": "Fitness",
}


def short_uuid(uuid) -> str:
    s = str(uuid).lower()
    return s[4:8] if s.endswith(GATT_BASE) else s


def service_name(uuid) -> str | None:
    """Klartext für Standard-Dienste, None für herstellerspezifische."""
    s = str(uuid).lower()
    if s.endswith(GATT_BASE):
        k = s[4:8]
        return SERVICES.get(k, f"Standard 0x{k}")
    return None


def char_name(uuid) -> str:
    k = short_uuid(uuid)
    if k in CHARS:
        return CHARS[k]
    return f"0x{k}" if len(k) == 4 else k[:8] + "…"


def appearance_text(value: int) -> str:
    if value in APPEARANCE_EXACT:
        return APPEARANCE_EXACT[value]
    return APPEARANCE_CAT.get(value >> 6, f"Code 0x{value:04x}")


def category_from(appearance, service_uuids) -> str | None:
    """Gerätetyp passiv aus Appearance oder beworbenen Diensten ableiten."""
    if isinstance(appearance, int) and appearance:
        if appearance in APPEARANCE_EXACT:
            return APPEARANCE_EXACT[appearance]
        cat = APPEARANCE_CAT.get(appearance >> 6)
        if cat:
            return cat
    for su in service_uuids or []:
        s = str(su).lower()
        if s.endswith(GATT_BASE) and s[4:8] in SERVICE_CAT:
            return SERVICE_CAT[s[4:8]]
    return None


def format_value(raw: bytes | None, full: bool = False) -> str:
    if raw is None:
        return ""
    if not raw:
        return "(leer)"
    try:
        txt = raw.decode("utf-8")
        if txt.isprintable():
            return txt
    except UnicodeDecodeError:
        pass
    hexstr = raw.hex(" ")
    return hexstr if full or len(hexstr) <= 24 else hexstr[:23] + "…"


# ── Tracker (AirTag & Co.) ──

def _uuid16(u) -> str:
    s = str(u).lower()
    return s[4:8] if s.endswith(GATT_BASE) else s


def tracker_type(manufacturer_data: dict, service_data: dict | None,
                 service_uuids: list | None) -> tuple[str, bool | None] | None:
    """→ (Typ, getrennt_vom_Besitzer) oder None.

    getrennt_vom_Besitzer: True = typischer Zustand, wenn ein fremder Tracker
    jemandem untergeschoben wurde; False = Besitzer ist in der Nähe; None = unbekannt.
    """
    apple = manufacturer_data.get(0x004C)
    if apple and len(apple) >= 2 and apple[0] == 0x12:  # Apple "Offline Finding" (Find My)
        return "AirTag/Find My", apple[1] >= 0x19
    sdata = {_uuid16(k): v for k, v in (service_data or {}).items()}
    if "fd5a" in sdata:
        return "Samsung SmartTag", None
    if "feaa" in sdata and sdata["feaa"] and sdata["feaa"][0] in (0x40, 0x41):
        return "Google Find My", sdata["feaa"][0] == 0x41
    uuids = {_uuid16(u) for u in (service_uuids or [])} | set(sdata)
    if uuids & {"feed", "feec"}:
        return "Tile", None
    return None


def fingerprint(manufacturer_data: dict, service_uuids: list | None, name: str,
                tx_power) -> tuple | None:
    """Merkmale, die beim Adresswechsel (MAC-Rotation) meist gleich bleiben."""
    mfr = tuple(sorted((mid, len(d), d[0] if d else -1) for mid, d in manufacturer_data.items()))
    uuids = tuple(sorted(_uuid16(u) for u in (service_uuids or [])))
    if not mfr and not uuids and not name:
        return None  # zu wenig Merkmale – nicht zusammenführen
    return mfr, uuids, name or "", tx_power
