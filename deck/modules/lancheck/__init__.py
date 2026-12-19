from __future__ import annotations

from ..base import DeckModule


class LanCheckModule(DeckModule):
    id = "lancheck"
    name = "LAN-Check"
    icon = "LAN"
    description = "Kabel identifizieren: was hängt am anderen Ende? (LLDP/CDP)"
    order = 22

    def available(self, app):
        if app.demo:
            return True, ""
        from ...netid import find_interfaces, helper_ready

        if not find_interfaces():
            return False, "keine LAN-Schnittstelle gefunden (HackerGadgets-Ethernet eingesteckt?)"
        if not helper_ready():
            return False, "Root-Helfer fehlt – install.sh erneut ausführen"
        return True, ""

    def create_screen(self, app):
        from .screens import LanCheckScreen

        return LanCheckScreen(demo=app.demo)
