"""Geplante Module (noch ohne Funktion) und das System-Modul."""

from __future__ import annotations

import platform
import sys

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Static

from .. import __version__, updater
from ..hw import battery_percent, bt_adapters
from .base import DeckModule


class _Planned(DeckModule):
    def available(self, app):
        return False, f"{self.name}: geplant für eine spätere Version"


class GpsModule(_Planned):
    id, name, icon, order = "gps", "GPS", "GPS", 20
    description = "Position, Satelliten, Wardriving-Log"


class SdrModule(_Planned):
    id, name, icon, order = "sdr", "SDR", "SDR", 40
    description = "Frequenzscanner (RTL-SDR)"


class SystemScreen(Screen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("u", "update", "Update installieren"),
        Binding("p", "check", "Auf Updates prüfen"),
        Binding("r", "restart", "Neustart"),
        Binding("f", "radio", "Funkchip prüfen"),
    ]

    def compose(self) -> ComposeResult:
        yield Static("SYSTEM", classes="title")
        yield Static(id="sysinfo", classes="panel")
        yield Static("UPDATE", classes="title")
        yield Static("…", id="update", classes="panel")
        yield Static("FUNKCHIP (ALL-IN-ONE-BOARD)", classes="title")
        yield Static("f = CC1101 / nRF24 an SPI erkennen", id="radio", classes="panel")
        yield Footer()

    def on_mount(self) -> None:
        self._busy = False
        self._update_info()
        self.set_interval(5, self._update_info)
        self.action_check()

    def _update_info(self) -> None:
        bat = battery_percent()
        adapters = ", ".join(bt_adapters()) or "keiner"
        self.query_one("#sysinfo", Static).update(
            f"Host:        {platform.node()}\n"
            f"Kernel:      {platform.release()} ({platform.machine()})\n"
            f"Python:      {sys.version.split()[0]}\n"
            f"Akku:        {f'{bat} %' if bat is not None else 'n/a'}\n"
            f"Bluetooth:   {adapters}"
        )

    def _show(self, text: str) -> None:
        self.query_one("#update", Static).update(text)

    def action_check(self) -> None:
        if not self._busy:
            self.run_worker(self._check(), exclusive=True)

    async def _check(self) -> None:
        self._busy = True
        self._show("Prüfe auf Updates …")
        st = await updater.check()
        head = f"Deck {__version__}  ·  {st.branch}  ·  {st.commit}\n" if st.commit else ""
        hint = "\n[b]u[/b] = jetzt installieren" if st.ok and st.behind else ""
        self._show(f"{head}{st.message}{hint}")
        self.app.update_available = st.ok and st.behind > 0
        self._busy = False

    def action_update(self) -> None:
        if not self._busy:
            self.run_worker(self._install(), exclusive=True)

    async def _install(self) -> None:
        self._busy = True
        self._show("Installiere Update …")
        ok, msg = await updater.update()
        if ok and msg != "Bereits aktuell":
            self.app.update_available = False
            self._show(f"[b green]Aktualisiert:[/]\n{msg}\n\n[b]r[/b] = Deck neu starten")
        elif ok:
            self._show(msg)
        else:
            self._show(f"[b red]Fehler:[/] {msg}")
        self._busy = False

    def action_radio(self) -> None:
        self.run_worker(self._radio(), group="radio")

    async def _radio(self) -> None:
        import asyncio

        from ..radio_detect import detect, format_result

        box = self.query_one("#radio", Static)
        if self.app.demo:
            box.update("Demo-Modus: Gerät /dev/spidev4.0\nErgebnis: CC1101 (Sub-GHz) [simuliert]")
            return
        box.update("Prüfe …")
        res = await asyncio.get_running_loop().run_in_executor(None, detect)
        box.update(format_result(res))

    def action_restart(self) -> None:
        self.app.restart_requested = True
        self.app.exit()


class SystemModule(DeckModule):
    id, name, icon, order = "system", "System", "SYS", 90
    description = "Akku, Adapter, Funkchip-Check, Update"

    def create_screen(self, app):
        return SystemScreen()
