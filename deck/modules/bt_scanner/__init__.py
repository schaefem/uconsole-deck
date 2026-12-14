from __future__ import annotations

from ...hw import bt_adapters
from ..base import DeckModule


class BtScannerModule(DeckModule):
    id = "bt_scanner"
    name = "Bluetooth-Scanner"
    icon = "BT "
    description = "BLE-Geräte finden und per Signalstärke orten"
    order = 10

    def available(self, app):
        if app.demo or bt_adapters():
            return True, ""
        return False, "Kein Bluetooth-Adapter gefunden (/sys/class/bluetooth/hci*)"

    def create_screen(self, app):
        from .screens import ScannerScreen
        from .service import create_service

        return ScannerScreen(create_service(demo=app.demo))
