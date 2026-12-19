"""Modul-Registry: eingebaute Module + Plugins über Entry Points."""

from __future__ import annotations

from importlib.metadata import entry_points

from .base import DeckModule

ENTRY_POINT_GROUP = "uconsole_deck.modules"


def _builtin() -> list[type[DeckModule]]:
    from .bt_scanner import BtScannerModule
    from .camsearch import CamSearchModule
    from .cc1101 import CC1101Module
    from .lancheck import LanCheckModule
    from .logbook import LogbookModule
    from .roomcheck import RoomCheckModule
    from .trackers import TrackerModule
    from .wlansec import WlanSecModule
    from .placeholders import GpsModule, SdrModule, SystemModule
    from .subghz import SubGhzModule
    from .wifi import WifiModule

    return [RoomCheckModule, BtScannerModule, TrackerModule, WifiModule, CamSearchModule, WlanSecModule, LanCheckModule, CC1101Module, SubGhzModule, GpsModule, SdrModule, LogbookModule, SystemModule]


def discover() -> list[DeckModule]:
    classes = _builtin()
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            cls = ep.load()
        except Exception:  # defektes Plugin darf das Menü nicht killen
            continue
        if cls not in classes:
            classes.append(cls)

    seen: set[str] = set()
    modules: list[DeckModule] = []
    for cls in classes:
        module = cls()
        if module.id in seen:
            continue
        seen.add(module.id)
        modules.append(module)
    return sorted(modules, key=lambda m: (m.order, m.name))


__all__ = ["DeckModule", "discover"]
