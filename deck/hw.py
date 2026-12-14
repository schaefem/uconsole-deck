"""Kleine Hardware-Helfer (Akku, Bluetooth-Adapter) über /sys."""

from __future__ import annotations

from pathlib import Path


def battery_percent() -> int | None:
    base = Path("/sys/class/power_supply")
    if not base.exists():
        return None
    for supply in base.iterdir():
        try:
            if (supply / "type").read_text().strip() == "Battery":
                return int((supply / "capacity").read_text().strip())
        except (OSError, ValueError):
            continue
    return None


def bt_adapters() -> list[str]:
    base = Path("/sys/class/bluetooth")
    if not base.exists():
        return []
    return sorted(p.name for p in base.glob("hci*") if ":" not in p.name)
