from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from rich.text import Text

from ...locator import LocatorScreen, fmt_dist, signal_bar
from ...logbook_ui import edit_note, toggle_favorite
from ...netgroup import RadioPickerScreen, group_networks
from ...tracking import StableOrder, Track
from ...ui import TitleBar
from ..bt_scanner.screens import CAM_STYLE, cam_cell
from ..wifi.service import WifiService
from .service import CamService


def fmt_bytes(n: float) -> str:
    for unit in ("B", "k", "M", "G"):
        if n < 1000:
            return f"{n:.0f}{unit}"
        n /= 1000
    return f"{n:.0f}T"


def details(t: Track) -> str:
    i = t.info
    text = (f"↑ {i.get('up_kbit', 0):.0f} kbit/s  ↓ {i.get('down_kbit', 0):.0f} kbit/s  ·  "
            f"gesamt ↑ {fmt_bytes(i.get('up', 0))} ↓ {fmt_bytes(i.get('down', 0))}")
    if i.get("oui"):
        text += f"  ·  {i['oui']}"
    if i.get("suspect"):
        text += f"  ·  [{CAM_STYLE}] CAM? [/] {i['suspect']}"
    return text


class CamApScreen(Screen):
    """Schritt 1: Netz wählen (Liste kommt vom normalen WLAN-Scan)."""

    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "choose", "Netz untersuchen"),
        Binding("u", "rescan", "Jetzt scannen"),
    ]

    def __init__(self, wifi: WifiService, cam: CamService, adapter: str) -> None:
        super().__init__()
        self.wifi = wifi
        self.cam = cam
        self.adapter = adapter
        self.order = StableOrder(4.0)

    def compose(self) -> ComposeResult:
        yield TitleBar("KAMERA-SUCHE · NETZ WÄHLEN")
        yield Static(f"Monitor-Adapter: {self.adapter}", classes="status")
        yield Static("Starte WLAN-Scan …", id="scaninfo", classes="status")
        yield DataTable(id="aps", cursor_type="row")
        yield Static("Wähle das WLAN der Unterkunft. Danach erscheinen alle Geräte darin.",
                     classes="status")

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns(
            "Signal", "dBm", "!", "SSID", "Bänder", "Zellen", "Hersteller")
        self.wifi.interval = 8.0
        await self.wifi.start()
        self._groups: dict[str, dict] = {}
        self.set_interval(1.0, self.refresh_table)
        self.query_one(DataTable).focus()

    async def on_unmount(self) -> None:
        await self.wifi.stop()
        await self.cam.stop()

    def refresh_table(self) -> None:
        groups = group_networks(self.wifi.visible())
        self._groups = {g["key"]: g for g in groups}
        reps = self.order.apply([g["best"] for g in groups])
        info = f"{len(groups)} Netze ({len(self.wifi.devices)} Funkzellen)"
        if self.wifi.error:
            info += f"  ·  Fehler: {self.wifi.error}"
        self.query_one("#scaninfo", Static).update(info)
        table = self.query_one(DataTable)
        sel = self._selected()
        table.clear()
        for rep in reps:
            g = self._groups.get(rep.address)
            if not g:
                continue
            mark = Text("CAM", style=CAM_STYLE) if g["suspect"] else Text("")
            name = Text("‹versteckt›", style="dim") if g["hidden"] else g["ssid"]
            table.add_row(signal_bar(rep.rssi), f"{rep.rssi:.0f}", mark, name,
                          "·".join(g["bands"]), str(len(g["members"])),
                          rep.vendor or "–", key=rep.address)
        if sel and sel in self._groups:
            try:
                table.move_cursor(row=table.get_row_index(sel), animate=False)
            except Exception:
                pass

    def _selected(self) -> str | None:
        table = self.query_one(DataTable)
        if not table.row_count:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate)[0].value
        except Exception:
            return None

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._open(event.row_key.value)

    def action_choose(self) -> None:
        self._open(self._selected())

    def _open(self, key: str | None) -> None:
        g = self._groups.get(key or "")
        if not g:
            return
        if len(g["members"]) == 1:
            self._monitor(g["members"][0])
        else:
            self.app.push_screen(RadioPickerScreen(g["ssid"], g["members"], self._monitor))

    def _monitor(self, t: Track) -> None:
        try:
            channel = int(t.info.get("channel"))
        except (TypeError, ValueError):
            self.notify("Kanal dieser Zelle unbekannt", severity="warning")
            return
        self.app.push_screen(CamStationsScreen(self.cam, t.address, t.label, channel))

    def action_rescan(self) -> None:
        self.run_worker(self.wifi.scan_once(), group="rescan")


class CamStationsScreen(Screen):
    """Schritt 2: alle Geräte im gewählten Netz, sortiert nach Upload."""

    LEGEND = ("CAM = Kamera-Hersteller/IoT-Chip oder dauerhafter Upload wie ein Videostream\n"
              "↑ = Gerät sendet  ·  ↓ = Gerät empfängt  ·  nur Kopfdaten, keine Inhalte")
    BINDINGS = [
        Binding("escape", "back", "Zurück"),
        Binding("o", "locate", "Orten"),
        Binding("space", "toggle_pause", "Pause"),
        Binding("s", "toggle_sort", "Sortierung"),
        Binding("N", "note", "Notiz"),
        Binding("asterisk", "favorite", "Favorit"),
    ]

    def __init__(self, cam: CamService, bssid: str, ssid: str, channel: int) -> None:
        super().__init__()
        self.cam = cam
        self.bssid = bssid
        self.ssid = ssid
        self.channel = channel
        self.order = StableOrder(3.0)
        self.by_upload = True

    def compose(self) -> ComposeResult:
        yield TitleBar("KAMERA-SUCHE · GERÄTE IM NETZ")
        yield Static(f"{self.ssid}  ·  {self.bssid}  ·  Kanal {self.channel}", classes="status")
        yield Static("Starte Mitschnitt …", id="caminfo", classes="status")
        yield DataTable(id="stations", cursor_type="row")

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns(
            "Signal", "dBm", "!", "Hersteller", "MAC", "↑ kbit/s", "↓ kbit/s", "Daten", "Zul.")
        await self.cam.start(self.channel, self.bssid)
        self.set_interval(1.0, self.refresh_table)
        self.query_one(DataTable).focus()

    async def action_back(self) -> None:
        await self.cam.stop()
        self.app.pop_screen()

    def refresh_table(self) -> None:
        cam = self.cam
        key = (lambda t: t.info.get("up_kbit", 0)) if self.by_upload else (lambda t: t.rssi)
        devs = self.order.apply(cam.visible(), key=key)
        sus = sum(1 for t in devs if t.info.get("suspect"))
        state = "⏸ PAUSE" if cam.paused else ("● läuft" if cam.running else "○ gestoppt")
        msg = (f"{len(devs)} Geräte  ·  {sus} verdächtig  ·  {state}  ·  "
               f"sortiert nach {'Upload' if self.by_upload else 'Signal'}")
        if cam.error:
            msg += f"  ·  [b red]Fehler:[/] {cam.error}"
        self.query_one("#caminfo", Static).update(msg)

        table = self.query_one(DataTable)
        sel = self._selected()
        table.clear()
        lb = self.app.logbook
        for t in devs:
            i = t.info
            if t.age < 3:
                lb.see("station", t.address, "", t.vendor, t.rssi, i.get("suspect"))
                if i.get("suspect") and not i.get("_logged"):
                    i["_logged"] = True
                    lb.event("station", t.address, f"Kamera-Verdacht in {self.ssid}: {i['suspect']}")
            table.add_row(signal_bar(t.rssi), f"{t.rssi:.0f}", cam_cell(t), t.vendor or "–",
                          lb.decorate("station", t.address, t.address), f"{i.get('up_kbit', 0):.0f}", f"{i.get('down_kbit', 0):.0f}",
                          fmt_bytes(i.get("up", 0) + i.get("down", 0)), f"{t.age:.0f}s",
                          key=t.address)
        if sel and sel in cam.devices:
            try:
                table.move_cursor(row=table.get_row_index(sel), animate=False)
            except Exception:
                pass

    def _selected(self) -> str | None:
        table = self.query_one(DataTable)
        if not table.row_count:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate)[0].value
        except Exception:
            return None

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._locate(event.row_key.value)

    def action_locate(self) -> None:
        self._locate(self._selected())

    def _locate(self, mac: str | None) -> None:
        if mac:
            self.app.push_screen(LocatorScreen(self.cam.devices, mac, "WLAN-GERÄT",
                                               stale_after=10, trend_window=4, details=details))

    def action_note(self) -> None:
        edit_note(self, "station", self._selected())

    def action_favorite(self) -> None:
        toggle_favorite(self, "station", self._selected())
        self.refresh_table()

    def action_toggle_pause(self) -> None:
        self.cam.paused = not self.cam.paused
        self.refresh_table()

    def action_toggle_sort(self) -> None:
        self.by_upload = not self.by_upload
        self.order.force()
        self.refresh_table()
