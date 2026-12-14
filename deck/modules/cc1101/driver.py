"""Minimaler CC1101-Treiber über SPI: Empfänger auf Frequenz stellen und RSSI messen.

Bewusst nur Empfang. Es werden keine Pakete dekodiert (dafür bräuchte es den
GDO0-Pin per GPIO); stattdessen misst der Chip die Signalstärke – genug für
Frequenzscan, Aktivitätsanzeige und Ortung eines Senders.
"""

from __future__ import annotations

import math
import random
import time

XTAL = 26_000_000
BANDS = [(300e6, 348e6), (387e6, 464e6), (779e6, 928e6)]  # gültige CC1101-Bereiche

# Register: ASK/OOK, ca. 200 kHz Empfangsbandbreite, kein Paketmodus
CONFIG = {
    0x02: 0x0D,  # IOCFG0
    0x03: 0x47,  # FIFOTHR
    0x08: 0x32,  # PKTCTRL0: asynchroner serieller Modus, unendliche Länge
    0x0B: 0x06,  # FSCTRL1: ZF
    0x0C: 0x00,  # FSCTRL0
    0x10: 0x87,  # MDMCFG4: RX-Bandbreite ~203 kHz
    0x11: 0x32,  # MDMCFG3
    0x12: 0x30,  # MDMCFG2: ASK/OOK, ohne Sync
    0x13: 0x22,  # MDMCFG1
    0x17: 0x30,  # MCSM1
    0x18: 0x18,  # MCSM0: automatisch kalibrieren beim Wechsel IDLE → RX
    0x19: 0x16,  # FOCCFG
    0x1B: 0x03,  # AGCCTRL2
    0x1C: 0x00,  # AGCCTRL1
    0x1D: 0x91,  # AGCCTRL0
    0x21: 0x56,  # FREND1
    0x22: 0x11,  # FREND0
    0x23: 0xE9, 0x24: 0x2A, 0x25: 0x00, 0x26: 0x1F,  # FSCAL3..0
    0x2C: 0x81, 0x2D: 0x35, 0x2E: 0x09,  # TEST2..0
}
SRES, SRX, SIDLE = 0x30, 0x34, 0x36
RSSI_REG, PARTNUM, VERSION = 0x34, 0x30, 0x31


def valid(hz: float) -> bool:
    return any(lo <= hz <= hi for lo, hi in BANDS)


class CC1101:
    def __init__(self, bus: int = 4, cs: int = 0) -> None:
        self.bus, self.cs = bus, cs
        self.spi = None

    def open(self) -> None:
        import spidev

        self.spi = spidev.SpiDev()
        self.spi.open(self.bus, self.cs)
        self.spi.max_speed_hz = 500_000
        self.spi.mode = 0
        self.strobe(SRES)
        time.sleep(0.01)
        if self.status(VERSION) in (0x00, 0xFF):
            raise RuntimeError("kein CC1101 an SPI gefunden")
        for reg, val in CONFIG.items():
            self.write(reg, val)

    def close(self) -> None:
        if self.spi:
            try:
                self.strobe(SIDLE)
                self.spi.close()
            except Exception:
                pass
            self.spi = None

    def strobe(self, cmd: int) -> None:
        self.spi.xfer2([cmd])

    def write(self, reg: int, val: int) -> None:
        self.spi.xfer2([reg & 0x3F, val & 0xFF])

    def status(self, reg: int) -> int:
        return self.spi.xfer2([reg | 0xC0, 0])[1]

    def tune(self, hz: float) -> None:
        if not valid(hz):
            raise ValueError(f"{hz / 1e6:.3f} MHz liegt außerhalb der CC1101-Bänder")
        f = int(hz * 65536 / XTAL)
        self.strobe(SIDLE)
        self.write(0x0D, (f >> 16) & 0xFF)
        self.write(0x0E, (f >> 8) & 0xFF)
        self.write(0x0F, f & 0xFF)
        self.strobe(SRX)
        time.sleep(0.0012)  # Kalibrierung + RSSI einschwingen

    def rssi(self) -> float:
        raw = self.status(RSSI_REG)
        return (raw - 256) / 2 - 74 if raw >= 128 else raw / 2 - 74

    def measure(self, hz: float) -> float:
        self.tune(hz)
        return self.rssi()


class DemoCC1101(CC1101):
    """Simuliert: Fernbedienung auf 433,92 MHz (alle paar Sekunden), Sensor auf 868,35 MHz."""

    def open(self) -> None:
        self._f = 433.92e6
        self._t0 = time.monotonic()

    def close(self) -> None:
        pass

    def tune(self, hz: float) -> None:
        if not valid(hz):
            raise ValueError("außerhalb der Bänder")
        self._f = hz

    def rssi(self) -> float:
        t = time.monotonic() - self._t0
        noise = -105 + random.gauss(0, 2)
        sig = noise
        for f0, period, dur, level in ((433.92e6, 4.0, 0.6, -45), (868.35e6, 7.0, 0.15, -60),
                                       (315.0e6, 11.0, 0.4, -70)):
            if t % period < dur:
                off = abs(self._f - f0) / 1e5
                sig = max(sig, level - 12 * off * off + random.gauss(0, 2))
        return sig

    def measure(self, hz: float) -> float:
        self.tune(hz)
        return self.rssi()
