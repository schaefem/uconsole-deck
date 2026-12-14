from __future__ import annotations

from pathlib import Path

from ..base import DeckModule


class CC1101Module(DeckModule):
    id = "cc1101"
    name = "Sub-GHz (CC1101)"
    icon = "RF "
    description = "Ohne Flipper: Frequenzen 300–928 MHz scannen, Funkaktivität sehen, Sender orten"
    order = 19

    def available(self, app):
        if app.demo:
            return True, ""
        try:
            import spidev  # noqa: F401
        except ImportError:
            return False, "Python-Paket 'spidev' fehlt (install.sh erneut ausführen)"
        if not Path("/dev/spidev4.0").exists():
            return False, "/dev/spidev4.0 fehlt – All-In-One-Board/SPI aktiv?"
        return True, ""

    def create_screen(self, app):
        from .driver import CC1101, DemoCC1101
        from .screens import ScanScreen

        return ScanScreen(DemoCC1101() if app.demo else CC1101())
