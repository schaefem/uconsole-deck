from __future__ import annotations

from ..base import DeckModule


class SubGhzModule(DeckModule):
    id = "subghz"
    name = "Sub-GHz (Flipper Zero)"
    icon = "SUB"
    description = "Funksignale 315/433/868/915 MHz über Flipper per USB empfangen"
    order = 18

    def available(self, app):
        from .service import SERIAL_OK

        if app.demo or SERIAL_OK:
            return True, ""
        return False, "pyserial fehlt (pip install pyserial)"

    def create_screen(self, app):
        from .screens import SubGhzScreen
        from .service import DemoSubGhzService, SubGhzService

        return SubGhzScreen(DemoSubGhzService() if app.demo else SubGhzService())
