"""Sub-GHz-Empfang über einen per USB angeschlossenen Flipper Zero (serielle CLI).

Hört per Band-Hopping 315/433/868/915 MHz ab und sammelt dekodierte Signale.
Reiner Empfang – es wird nichts gesendet.
"""

from __future__ import annotations

import random
import re
import threading
import time

BANDS = [(315_000_000, "315"), (433_920_000, "433"), (868_350_000, "868"), (915_000_000, "915")]
DWELL = 4.0  # Sekunden pro Band
MAX_AGE = 180  # Signale nach X s ohne Empfang entfernen

try:
    import serial
    from serial.tools import list_ports

    SERIAL_OK = True
except ImportError:  # pyserial optional
    SERIAL_OK = False


def find_flipper_port() -> str | None:
    """Bewusst streng, damit kein anderes ttyACM-Gerät erwischt wird."""
    if not SERIAL_OK:
        return None
    try:
        ports = list(list_ports.comports())
    except Exception:
        return None
    for p in ports:
        if "flipper" in f"{p.description} {p.manufacturer or ''} {p.product or ''}".lower():
            return p.device
    for p in ports:
        if p.vid == 0x0483 and p.pid == 0x5740:  # STM32 Virtual COM Port
            return p.device
    return None


def parse_protocol(line: str, current: str | None) -> str | None:
    if line.lower().startswith("protocol:"):
        return line.split(":", 1)[1].strip()
    if m := re.match(r"^([A-Za-z][\w\-/ ]+?)\s+\d+\s?bit", line):
        return m.group(1).strip()
    return current


KEY_RE = re.compile(r"[Kk]ey:?\s*((?:0x)?[0-9A-Fa-f][0-9A-Fa-f ]{2,})")


class SubGhzService:
    def __init__(self) -> None:
        self.signals: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.status = "inaktiv"
        self.connected = False
        self.band: str | None = None
        self.paused = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    async def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()

    def add_signal(self, protocol: str, key: str, band: str, freq: int) -> None:
        norm = key.replace(" ", "").upper()
        norm = norm[2:] if norm.startswith("0X") else norm
        ident, now = f"{protocol}:{norm}", time.time()
        with self.lock:
            e = self.signals.get(ident)
            if e:
                e.update(count=e["count"] + 1, last=now, band=band, freq=freq)
            else:
                self.signals[ident] = {"protocol": protocol, "key": norm, "band": band,
                                       "freq": freq, "count": 1, "first": now, "last": now}

    def snapshot(self) -> list[dict]:
        now = time.time()
        with self.lock:
            for k in [k for k, e in self.signals.items() if now - e["last"] > MAX_AGE]:
                del self.signals[k]
            return sorted(self.signals.values(), key=lambda e: e["last"], reverse=True)

    def clear(self) -> None:
        with self.lock:
            self.signals.clear()

    # ── Flipper-Thread ──

    @staticmethod
    def _is_flipper(ser) -> bool:
        try:
            ser.reset_input_buffer()
            ser.write(b"\r\n")
            time.sleep(0.2)
            ser.reset_input_buffer()
            ser.write(b"device_info\r\n")
            end, buf = time.time() + 1.5, ""
            while time.time() < end:
                if raw := ser.readline():
                    buf += raw.decode("utf-8", "ignore").lower()
                    if any(k in buf for k in ("flipper", "hardware_name", "firmware_version")):
                        return True
            return False
        except Exception:
            return False

    def _run(self) -> None:
        if not SERIAL_OK:
            self.status = "pyserial fehlt (pip install pyserial)"
            return
        ser, idx = None, 0

        def close() -> None:
            nonlocal ser
            if ser is not None:
                try:
                    ser.write(b"\x03")
                    ser.close()
                except Exception:
                    pass
                ser = None
            self.connected = False

        try:
            while not self._stop.is_set():
                if self.paused:
                    close()
                    self.status = "pausiert"
                    time.sleep(0.3)
                    continue
                if ser is None:
                    port = find_flipper_port()
                    if not port:
                        self.status = "kein Flipper am USB gefunden"
                        time.sleep(1.5)
                        continue
                    try:
                        ser = serial.Serial(port, 115200, timeout=0.3)
                        time.sleep(0.3)
                    except Exception:
                        self.status, ser = "Port lässt sich nicht öffnen", None
                        time.sleep(1.5)
                        continue
                    if not self._is_flipper(ser):
                        close()
                        self.status = f"{port}: kein Flipper (Antwort fehlt)"
                        time.sleep(2)
                        continue
                    self.connected, self.status = True, f"verbunden ({port})"

                freq, label = BANDS[idx]
                self.band = label
                try:
                    ser.reset_input_buffer()
                    ser.write(f"subghz rx {freq} 0\r\n".encode())
                except Exception:
                    close()
                    continue
                protocol, end = None, time.time() + DWELL
                while time.time() < end and not self._stop.is_set() and not self.paused:
                    try:
                        raw = ser.readline()
                    except Exception:
                        close()
                        break
                    line = raw.decode("utf-8", "ignore").strip() if raw else ""
                    if not line:
                        continue
                    if "Other application" in line or "close it first" in line:
                        self.status = "Flipper-App aktiv – bitte ins Hauptmenü"
                        continue
                    protocol = parse_protocol(line, protocol)
                    if m := KEY_RE.search(line):
                        self.add_signal(protocol or "?", m.group(1), label, freq)
                if ser is not None:
                    try:
                        ser.write(b"\x03")
                        time.sleep(0.1)
                        ser.reset_input_buffer()
                    except Exception:
                        close()
                idx = (idx + 1) % len(BANDS)
        finally:
            close()


class DemoSubGhzService(SubGhzService):
    _PROTOS = [("Princeton", "433"), ("CAME", "433"), ("Nice FLO", "433"),
               ("KeeLoq", "868"), ("Holtek", "315"), ("Linear", "315")]

    def _run(self) -> None:
        self.connected, self.status, idx = True, "verbunden (Demo)", 0
        keys = {p: f"{random.randrange(1 << 24):06X}" for p, _ in self._PROTOS}
        while not self._stop.is_set():
            freq, label = BANDS[idx]
            self.band = label
            end = time.time() + 1.5
            while time.time() < end and not self._stop.is_set():
                time.sleep(0.3)
                if not self.paused and random.random() < 0.25:
                    p, b = random.choice(self._PROTOS)
                    if b == label:
                        self.add_signal(p, keys[p], label, freq)
            idx = (idx + 1) % len(BANDS)
