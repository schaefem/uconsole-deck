from __future__ import annotations

import shutil

from ..base import DeckModule


class WifiModule(DeckModule):
    id = "wifi"
    name = "WLAN-Scanner"
    icon = "WLN"
    description = "Netze finden, Verschlüsselung prüfen, Access Points orten"
    order = 15

    def available(self, app):
        if app.demo or shutil.which("nmcli") or shutil.which("iw"):
            return True, ""
        return False, "Weder nmcli noch iw installiert"

    def create_screen(self, app):
        from .screens import WifiScreen
        from .service import DemoWifiService, WifiService

        return WifiScreen(DemoWifiService() if app.demo else WifiService())
