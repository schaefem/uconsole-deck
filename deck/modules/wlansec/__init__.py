from __future__ import annotations

from ..base import DeckModule


class WlanSecModule(DeckModule):
    id = "wlansec"
    name = "WLAN-Sicherheit"
    icon = "SEC"
    description = "Versteckte Netze aufdecken; Passwortstärke des EIGENEN WLANs prüfen (passiv)"
    order = 17

    def available(self, app):
        if app.demo:
            return True, ""
        from ...monitor import helper_ready, monitor_adapter

        if monitor_adapter() is None:
            return False, "braucht einen WLAN-Stick mit Monitor-Modus (z. B. MT7612U)"
        if not helper_ready():
            return False, "Helfer fehlt – bitte install.sh erneut ausführen"
        return True, ""

    def create_screen(self, app):
        from ...monitor import monitor_adapter
        from ..wifi.service import DemoWifiService, WifiService
        from .screens import WlanSecScreen

        if app.demo:
            return WlanSecScreen(DemoWifiService(), None, demo=True)
        phy = monitor_adapter()
        return WlanSecScreen(WifiService(), phy, demo=False)
