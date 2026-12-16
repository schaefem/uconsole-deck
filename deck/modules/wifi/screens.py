from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from ...locator import LocatorScreen, fmt_dist, signal_bar
from ..bt_scanner.screens import CAM_STYLE, cam_cell
from ...logbook_ui import edit_note, toggle_favorite
from ...tracking import StableOrder, Track
from ...ui import TitleBar, spinner
from .service import WifiService

SYMBOL = {"offen": "○", "wep": "◐", "wpa": "●"}


def security_text(t: Track) -> str:
    auth = t.info.get("auth")
    band = f"{t.info.get('band', '?')} · Kanal {t.info.get('channel', '?')}"
    if auth == "offen":
        text = f"[b red]○ OFFEN – UNVERSCHLÜSSELT[/]  ·  {band}"
    elif auth == "wep":
        text = f"[b yellow]◐ WEP – VERALTET/UNSICHER[/]  ·  {band}"
    else:
        text = f"● {t.info.get('security', 'WPA')}  ·  {band}"
    if t.info.get("oui"):
        text += f"  ·  {t.info['oui']}"
    if t.info.get("suspect"):
        text += f"  ·  [{CAM_STYLE}] CAM? [/] {t.info['suspect']}"
    return text


class WifiScreen(Screen):
    LEGEND = ("○ offen (unverschlüsselt)   ◐ WEP (unsicher)   ● WPA/WPA2/WPA3\n"
              "CAM = Hersteller/Name typisch für (versteckte) Kameras")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "locate", "Orten"),
        Binding("space", "toggle_pause", "Pause"),
        Binding("plus", "faster", "Scan +"),
        Binding("minus", "slower", "Scan −"),
        Binding("s", "toggle_sort", "Sortierung"),
        Binding("u", "rescan", "Jetzt scannen"),
        Binding("N", "note", "Notiz"),
        Binding("asterisk", "favorite", "Favorit"),
    ]

    def __init__(self, service: WifiService) -> None:
        super().__init__()
        self.service = service
        self.order = StableOrder(4.0)
        self._frame = 0

    def compose(self) -> ComposeResult:
        yield TitleBar("WLAN-SCANNER")
        yield Static("Starte Scan …", id="scaninfo", classes="status")
        yield DataTable(id="nets", cursor_type="row")

    async def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Signal", "dBm", "~Dist", " ", "!", "SSID", "Band", "Kanal", "Hersteller",
                          "BSSID", "Sicherheit")
        await self.service.start()
        self.set_interval(0.5, self.refresh_table)
        table.focus()

    async def on_unmount(self) -> None:
        await self.service.stop()

    def on_screen_resume(self) -> None:
        self.service.fast = False

    def refresh_table(self) -> None:
        svc = self.service
        self._frame += 1
        info = self.query_one("#scaninfo", Static)
        nets = self.order.apply(svc.visible())
        state = "[b]⏸ PAUSE[/b]" if svc.paused else f"{spinner(self._frame)} alle {svc.effective_interval:.0f} s"
        msg = f"{len(nets)} Netze  ·  {state}  ·  Quelle: {svc.backend or '…'}"
        if svc.error:
            msg += f"  ·  [b red]Fehler:[/] {svc.error}"
        info.update(msg)

        table = self.query_one(DataTable)
        selected = self._selected()
        table.clear()
        lb = self.app.logbook
        for t in nets:
            if t.age < 15:
                lb.see("wifi", t.address, t.name, t.vendor, t.rssi, t.info.get("suspect"))
            table.add_row(
                signal_bar(t.rssi), f"{t.rssi:.0f}", fmt_dist(t.distance_m()),
                SYMBOL.get(t.info.get("auth"), " "), cam_cell(t), lb.decorate("wifi", t.address, t.label), t.info.get("band", "?"),
                str(t.info.get("channel", "?")), t.vendor or "–", t.address, t.info.get("security", ""),
                key=t.address,
            )
        if selected and selected in svc.devices:
            try:
                table.move_cursor(row=table.get_row_index(selected), animate=False)
            except Exception:
                pass

    def _selected(self) -> str | None:
        table = self.query_one(DataTable)
        if table.row_count == 0:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate)[0].value
        except Exception:
            return None

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._locate(event.row_key.value)

    def action_locate(self) -> None:
        self._locate(self._selected())

    def _locate(self, bssid: str | None) -> None:
        if not bssid:
            return
        self.service.fast = True
        self.app.push_screen(
            LocatorScreen(self.service.devices, bssid, "WLAN", stale_after=20,
                          trend_window=10, details=security_text)
        )

    def action_note(self) -> None:
        b = self._selected()
        t = self.service.devices.get(b) if b else None
        edit_note(self, "wifi", b, t.label if t else "")

    def action_favorite(self) -> None:
        b = self._selected()
        t = self.service.devices.get(b) if b else None
        toggle_favorite(self, "wifi", b, t.label if t else "")
        self.refresh_table()

    def action_toggle_pause(self) -> None:
        self.service.paused = not self.service.paused
        self.refresh_table()

    def action_faster(self) -> None:
        self.service.interval = max(3.0, self.service.interval - 3)
        self.refresh_table()

    def action_slower(self) -> None:
        self.service.interval = min(60.0, self.service.interval + 3)
        self.refresh_table()

    def action_toggle_sort(self) -> None:
        self.order.descending = not self.order.descending
        self.order.force()
        self.refresh_table()

    def action_rescan(self) -> None:
        self.run_worker(self.service.scan_once(), group="rescan")
