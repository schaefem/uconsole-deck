from __future__ import annotations

from ..base import DeckModule


class CamSearchModule(DeckModule):
    id = "camsearch"
    name = "Geräte im WLAN suchen"
    icon = "CAM"
    description = "Geräte in einem WLAN finden – versteckte Kameras an Hersteller und Upload erkennen"
    order = 16

    def available(self, app):
        if app.demo:
            return True, ""
        from ...monitor import helper_ready, monitor_adapter

        if monitor_adapter() is None:
            return False, "braucht einen WLAN-Stick mit Monitor-Modus (z. B. MT7612U, MT7921AU, AR9271)"
        if not helper_ready():
            return False, "Helfer fehlt – bitte install.sh erneut ausführen"
        return True, ""

    def create_screen(self, app):
        from ...monitor import monitor_adapter
        from ..wifi.service import DemoWifiService, WifiService
        from .screens import CamApScreen
        from .service import CamService, DemoCamService

        if app.demo:
            return CamApScreen(DemoWifiService(), DemoCamService(None), "Demo-Adapter")
        phy = monitor_adapter()
        return CamApScreen(WifiService(), CamService(phy), phy.label if phy else "–")
