from __future__ import annotations

import time

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Footer, Static

from .service import BANDS, SubGhzService


class SubGhzScreen(Screen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("space", "toggle_pause", "Pause"),
        Binding("c", "clear", "Leeren"),
    ]

    def __init__(self, service: SubGhzService) -> None:
        super().__init__()
        self.service = service
        self._known = 0

    def compose(self) -> ComposeResult:
        yield Static("SUB-GHZ · FLIPPER ZERO", classes="title")
        yield Static(id="state", classes="status")
        yield Static(id="bands", classes="status")
        yield DataTable(id="signals", cursor_type="row")
        yield Static(id="hint", classes="status")
        yield Footer()

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns("Nr", "Protokoll", "Key", "Band", "Anzahl", "Zuletzt")
        await self.service.start()
        self.set_interval(0.5, self.refresh_view)

    async def on_unmount(self) -> None:
        await self.service.stop()

    def refresh_view(self) -> None:
        svc = self.service
        dot = "[b green]●[/]" if svc.connected else "[b red]●[/]"
        self.query_one("#state", Static).update(f"{dot} {svc.status}")
        bands = "  ".join(
            f"[reverse] {lab} [/]" if lab == svc.band and svc.connected else f" {lab} "
            for _, lab in BANDS
        )
        self.query_one("#bands", Static).update(f"Bänder (MHz): {bands}   · reiner Empfang")
        hint = self.query_one("#hint", Static)
        hint.update(
            "Fernbedienung o. Ä. auslösen …" if svc.connected else
            "Flipper per USB anschließen und im Hauptmenü lassen (keine App offen)"
        )

        signals = svc.snapshot()
        if len(signals) > self._known:
            self.app.sound.play("ping")
        self._known = len(signals)

        table = self.query_one(DataTable)
        table.clear()
        now = time.time()
        for i, s in enumerate(signals, 1):
            table.add_row(f"F{i}", s["protocol"], s["key"], f"{s['band']} MHz",
                          f"×{s['count']}", f"vor {now - s['last']:.0f} s")

    def action_toggle_pause(self) -> None:
        self.service.paused = not self.service.paused

    def action_clear(self) -> None:
        self.service.clear()
        self._known = 0
