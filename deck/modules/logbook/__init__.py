from __future__ import annotations

from ..base import DeckModule


class LogbookModule(DeckModule):
    id = "logbook"
    name = "Logbuch"
    icon = "LOG"
    description = "Alle gesehenen Geräte, Notizen, Favoriten, Ereignisse, CSV-Export"
    order = 80

    def create_screen(self, app):
        from .screens import LogbookScreen

        return LogbookScreen()
