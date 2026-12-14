"""WLAN-Sicherheit: Netzliste mit aufgedeckten versteckten SSIDs + Passwort-Test."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from ...logbook import EXPORT_DIR
from ...tracking import StableOrder
from ...ui import TitleBar
from ..bt_scanner.screens import CAM_STYLE, ConfirmScreen
from ..wifi.screens import SYMBOL
from ..wifi.service import WifiService
from .service import (DemoHandshake, DemoReveal, HandshakeService, RevealService)

OK_STYLE = "bold #000000 on #40C040"


class WlanSecScreen(Screen):
    LEGEND = ("versteckt = Netz sendet seinen Namen nicht  ·  aufgedeckt = Name aus Anmeldung erkannt\n"
              "Passwort-Test (Taste t) nur fürs EIGENE WLAN – es wird nur zugehört, nichts gesendet.")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("t", "test", "Passwort-Test (eigenes WLAN)"),
        Binding("u", "rescan", "Jetzt scannen"),
    ]

    def __init__(self, wifi: WifiService, phy, demo: bool) -> None:
        super().__init__()
        self.wifi = wifi
        self.phy = phy
        self.demo = demo
        self.reveal: RevealService = DemoReveal(None) if demo else RevealService(phy)
        self.order = StableOrder(4.0)

    def compose(self) -> ComposeResult:
        yield TitleBar("WLAN-SICHERHEIT")
        yield Static(id="secinfo", classes="status")
        yield DataTable(id="nets", cursor_type="row")
        yield Static("Versteckte Netze werden aufgedeckt, sobald sich dort ein Gerät anmeldet.",
                     classes="status")

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns(
            "Signal", "dBm", " ", "SSID", "Status", "Band", "Kanal", "Hersteller", "BSSID")
        self.wifi.interval = 8.0
        await self.wifi.start()
        await self.reveal.start()
        self.set_interval(1.0, self.refresh_table)
        self.query_one(DataTable).focus()

    async def on_unmount(self) -> None:
        await self.wifi.stop()
        await self.reveal.stop()

    def refresh_table(self) -> None:
        nets = self.order.apply(self.wifi.visible())
        # Kanäle versteckter Netze an den Reveal-Dienst geben
        hidden_channels = []
        for t in nets:
            if self._is_hidden(t):
                try:
                    hidden_channels.append(int(t.info.get("channel")))
                except (TypeError, ValueError):
                    pass
        self.reveal.set_channels(hidden_channels)
        if self.demo:
            self.reveal._targets = [t.address for t in nets if self._is_hidden(t)]

        n_hidden = sum(1 for t in nets if self._is_hidden(t))
        n_revealed = sum(1 for t in nets if self._revealed(t))
        info = f"{len(nets)} Netze  ·  {n_hidden} versteckt  ·  {n_revealed} aufgedeckt"
        if self.reveal.current:
            info += f"  ·  höre Kanal {self.reveal.current}"
        if self.reveal.error:
            info += f"  ·  [b red]{self.reveal.error}[/]"
        self.query_one("#secinfo", Static).update(info)

        table = self.query_one(DataTable)
        sel = self._selected()
        table.clear()
        for t in nets:
            hidden = self._is_hidden(t)
            revealed = self.reveal.ssids.get(t.address, {}).get("ssid") if hidden else ""
            if hidden and revealed:
                name = Text(revealed, style="italic")
                status = Text("aufgedeckt", style=OK_STYLE)
            elif hidden:
                name = Text("‹versteckt›", style="dim")
                status = Text("versteckt")
            else:
                name = Text(t.label)
                status = Text("")
            mark = Text("SEC", style=CAM_STYLE) if t.info.get("suspect") else Text("")
            table.add_row(self._bar(t), f"{t.rssi:.0f}", mark, name, status,
                          t.info.get("band", "?"), str(t.info.get("channel", "?")),
                          t.vendor or "–", t.address, key=t.address)
        if sel and sel in self.wifi.devices:
            try:
                table.move_cursor(row=table.get_row_index(sel), animate=False)
            except Exception:
                pass

    @staticmethod
    def _is_hidden(t) -> bool:
        return not t.name or t.name == "<versteckt>"

    def _revealed(self, t) -> bool:
        return self._is_hidden(t) and bool(self.reveal.ssids.get(t.address, {}).get("ssid"))

    def _bar(self, t) -> str:
        from ...locator import signal_bar

        return signal_bar(t.rssi)

    def _selected(self) -> str | None:
        table = self.query_one(DataTable)
        if not table.row_count:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate)[0].value
        except Exception:
            return None

    def action_test(self) -> None:
        bssid = self._selected()
        t = self.wifi.devices.get(bssid or "")
        if not t:
            return
        try:
            channel = int(t.info.get("channel"))
        except (TypeError, ValueError):
            self.notify("Kanal dieses Netzes unbekannt", severity="warning")
            return
        name = self.reveal.ssids.get(bssid, {}).get("ssid") or t.label

        def go(ok: bool | None) -> None:
            if ok:
                svc = (DemoHandshake(None, bssid, channel) if self.demo
                       else HandshakeService(self.phy, bssid, channel))
                self.app.push_screen(HandshakeScreen(svc, name))

        self.app.push_screen(
            ConfirmScreen(
                f"[b]Passwort-Test für „{name}“[/b]\n\n"
                "[b red]Nur für dein EIGENES WLAN.[/]\n"
                "Das Deck wartet, bis sich ein Gerät anmeldet, und schneidet den Handshake mit. "
                "Damit lässt sich offline prüfen, wie stark das Passwort ist. Es wird nur "
                "zugehört – nichts gesendet, niemand wird getrennt.\n\n"
                "Du bestätigst, dass du dieses Netz betreibst bzw. das Passwort kennst. Starten?"
            ),
            go,
        )

    def action_rescan(self) -> None:
        self.run_worker(self.wifi.scan_once(), group="rescan")


class HandshakeScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Zurück")]

    def __init__(self, service, name: str) -> None:
        super().__init__()
        self.service = service
        self.name_ = name

    def compose(self) -> ComposeResult:
        yield TitleBar("PASSWORT-TEST · HANDSHAKE")
        yield Static(f"Netz: {self.name_}  ·  {self.service.bssid}  ·  Kanal {self.service.channel}",
                     classes="status")
        yield Static(id="hsstate", classes="panel")
        yield Static(id="hshint", classes="status")

    async def on_mount(self) -> None:
        await self.service.start()
        self.set_interval(0.5, self.refresh_view)

    async def action_back(self) -> None:
        await self.service.stop()
        self.app.pop_screen()

    def refresh_view(self) -> None:
        svc = self.service
        boxes = " ".join(f"[{OK_STYLE}] M{i} [/]" if i in svc.messages else f" M{i} " for i in (1, 2, 3, 4))
        state = f"Handshake-Teile: {boxes}\n\n"
        if svc.error:
            state += f"[b red]Fehler:[/] {svc.error}"
            hint = "Stick mit Monitor-Modus eingesteckt? install.sh gelaufen?"
        elif svc.done:
            state += f"[{OK_STYLE}] ✓ Handshake erfasst [/]\nGespeichert: {svc.path}"
            hint = ("So prüfst du die Passwortstärke offline (auf einem PC):\n"
                    f"  aircrack-ng -w <wortliste.txt> \"{svc.path}\"\n"
                    "Knackt aircrack es in Minuten, ist das Passwort zu schwach.")
        else:
            state += "Warte, bis sich ein Gerät mit dem Netz verbindet …\n" \
                     "(Handy kurz vom WLAN trennen und wieder verbinden beschleunigt das.)"
            hint = "Reines Zuhören – es wird nichts gesendet, niemand getrennt."
        self.query_one("#hsstate", Static).update(state)
        self.query_one("#hshint", Static).update(hint)
        if svc.done and not getattr(self, "_logged", False):
            self._logged = True
            self.app.logbook.event("wifi", svc.bssid, f"WPA-Handshake von „{self.name_}“ erfasst "
                                                      "(Passwort-Test, eigenes Netz)")
