"""Erkennt, welcher Funkchip am SPI des All-In-One-Boards hängt (CC1101 oder nRF24L01).

Zerstörungsfrei: liest nur Kennungs-/Statusregister. Der einzige Schreibtest
(nRF24, Register RF_CH) sichert den alten Wert und stellt ihn wieder her.
Braucht das Paket `spidev` und Zugriff auf /dev/spidevX.Y (Gruppe spi oder Root).
"""

from __future__ import annotations

SPI_BUS, SPI_CS, SPI_SPEED = 4, 0, 500_000


def detect(bus: int = SPI_BUS, cs: int = SPI_CS) -> dict:
    res = {"device": f"/dev/spidev{bus}.{cs}", "error": None, "cc1101": None, "nrf24": None,
           "verdict": ""}
    try:
        import spidev
    except ImportError:
        res["error"] = "Python-Paket 'spidev' fehlt (pip install spidev)"
        return res
    spi = spidev.SpiDev()
    try:
        spi.open(bus, cs)
    except PermissionError:
        res["error"] = f"Keine Rechte auf {res['device']} (Gruppe 'spi' oder sudo)"
        return res
    except FileNotFoundError:
        res["error"] = f"{res['device']} existiert nicht – Board angesteckt, SPI aktiv?"
        return res
    spi.max_speed_hz, spi.mode = SPI_SPEED, 0
    try:
        # CC1101: Statusregister mit Read- + Burst-Bit (0xC0) lesen
        partnum = spi.xfer2([0x30 | 0xC0, 0])[1]
        version = spi.xfer2([0x31 | 0xC0, 0])[1]
        res["cc1101"] = {"partnum": partnum, "version": version,
                         "ok": version not in (0x00, 0xFF)}
        # nRF24L01: RF_CH schreiben/zurücklesen, Original wiederherstellen
        config = spi.xfer2([0x00, 0])[1]
        orig = spi.xfer2([0x05, 0])[1]
        spi.xfer2([0x20 | 0x05, 0x0A])
        back = spi.xfer2([0x05, 0])[1]
        spi.xfer2([0x20 | 0x05, orig])
        res["nrf24"] = {"config": config, "ok": back == 0x0A}
    except Exception as exc:
        res["error"] = f"SPI-Fehler: {exc}"
    finally:
        try:
            spi.close()
        except Exception:
            pass

    cc = bool(res["cc1101"] and res["cc1101"]["ok"])
    nrf = bool(res["nrf24"] and res["nrf24"]["ok"])
    res["verdict"] = (
        "nRF24L01 (2,4 GHz)" if nrf and not cc else
        "CC1101 (Sub-GHz)" if cc and not nrf else
        "mehrdeutig – beide Tests schlagen an" if cc and nrf else
        "kein Chip hat eindeutig geantwortet"
    )
    return res


def format_result(res: dict) -> str:
    lines = [f"Gerät: {res['device']}"]
    if res["error"]:
        return "\n".join(lines + [f"Fehler: {res['error']}"])
    if c := res["cc1101"]:
        lines.append(f"CC1101: PARTNUM 0x{c['partnum']:02X}, VERSION 0x{c['version']:02X} "
                     f"→ {'antwortet' if c['ok'] else 'keine sinnvolle Antwort'}")
    if n := res["nrf24"]:
        lines.append(f"nRF24:  CONFIG 0x{n['config']:02X}, Schreib-/Lesetest "
                     f"{'bestanden' if n['ok'] else 'fehlgeschlagen'}")
    lines.append(f"Ergebnis: {res['verdict']}")
    return "\n".join(lines)
