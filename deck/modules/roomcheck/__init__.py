from __future__ import annotations

from ..base import DeckModule


class RoomCheckModule(DeckModule):
    id = "roomcheck"
    name = "Raum-Check"
    icon = "CHK"
    description = "Ein Knopf: Bluetooth, WLAN und Kameras prüfen – mit Bericht (z. B. Hotelzimmer)"
    order = 5

    def create_screen(self, app):
        from .screens import RoomCheckScreen

        return RoomCheckScreen()
