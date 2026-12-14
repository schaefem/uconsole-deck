from __future__ import annotations

from ..base import DeckModule


class TrackerModule(DeckModule):
    id = "trackers"
    name = "Tracker-Warnung"
    icon = "TRK"
    description = "Warnt, wenn dir ein AirTag, SmartTag, Tile o. Ä. folgt"
    order = 12

    def available(self, app):
        from ..bt_scanner import BtScannerModule

        return BtScannerModule().available(app)

    def create_screen(self, app):
        from ..bt_scanner.service import create_service
        from .screens import TrackerScreen

        return TrackerScreen(create_service(demo=app.demo), demo=app.demo)
