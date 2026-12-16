from __future__ import annotations

import time

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from ...locator import LocatorScreen, fmt_dist, signal_bar
from ...logbook_ui import edit_note, toggle_favorite
from ...netgroup import group_networks
from ...tracking import StableOrder, Track
from ...ui import DIM, GOLD, GREEN, ORANGE, RED, spinner

HIGH_KBIT = 300  # ab hier gilt der Upload als auffällig hoch (Videostream-Verdacht)


def rate_text(kbit: float, up: bool = False) -> Text:
    """Datenrate farblich abgestuft – hoher Upload wird besonders markiert."""
    v = kbit or 0.0
    if up and v >= HIGH_KBIT:
        return Text(f"⇡{v:.0f}", style=f"bold {RED}")
    if v >= HIGH_KBIT:
        return Text(f"{v:.0f}", style=f"bold {GOLD}")
    if v >= 50:
        return Text(f"{v:.0f}", style=ORANGE)
    if v >= 5:
        return Text(f"{v:.0f}", style=GREEN)
    return Text(f"{v:.0f}", style=DIM)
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

    LEGEND = ("Bei einem Netz mit 2,4 und 5 GHz fragt das Deck, welches Band belauscht werden soll.\n"
              "Ein Band = fester Kanal (stabil). Kameras hängen meist auf 2,4 GHz.")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "choose", "Netz untersuchen"),
        Binding("a", "scan_all", "Alle Netze durchsuchen"),
        Binding("u", "rescan", "Jetzt scannen"),
    ]

    def __init__(self, wifi: WifiService, cam: CamService, adapter: str) -> None:
        super().__init__()
        self.wifi = wifi
        self.cam = cam
        self.adapter = adapter
        self.order = StableOrder(4.0)

    def compose(self) -> ComposeResult:
        yield TitleBar("GERÄTE IM WLAN · NETZ WÄHLEN")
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
        cells = []
        for m in g["members"]:
            try:
                ch = int(m.info.get("channel"))
            except (TypeError, ValueError):
                continue
            cells.append({"channel": ch, "bssid": m.address})
        if not cells:
            self.notify("Kanäle dieses Netzes unbekannt", severity="warning")
            return
        bands: dict[str, list[dict]] = {}
        for c in cells:
            bands.setdefault("2,4 GHz" if c["channel"] <= 14 else "5 GHz", []).append(c)
        if len(bands) <= 1:  # nur ein Band → direkt, kein Bandwechsel
            self._monitor(g["ssid"], cells)
            return
        options = []
        for label in ("2,4 GHz", "5 GHz"):
            if label in bands:
                note = "fester Kanal" if len(bands[label]) == 1 else "wechselt Kanäle"
                options.append({"label": label, "cells": bands[label], "note": note})
        options.append({"label": "Beide Bänder", "cells": cells, "note": "wechselt Kanäle"})
        self.app.push_screen(BandPickerScreen(g["ssid"], options,
                                              lambda cells: self._monitor(g["ssid"], cells)))

    def _monitor(self, ssid: str, cells: list[dict]) -> None:
        self.app.push_screen(CamStationsScreen(self.cam, ssid, cells))

    def action_scan_all(self) -> None:
        self.app.push_screen(AllScanScreen(self.wifi, self.cam))

    def action_rescan(self) -> None:
        self.run_worker(self.wifi.scan_once(), group="rescan")


class BandPickerScreen(Screen):
    """Netz hat 2,4 und 5 GHz – welches Band belauschen?"""

    LEGEND = "Ein Band = fester Kanal (stabil). „Beide Bänder“ wechselt die Kanäle."
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "pick", "Dieses Band"),
    ]

    def __init__(self, ssid, options, on_pick):
        super().__init__()
        self.ssid = ssid
        self.options = options
        self.on_pick = on_pick

    def compose(self) -> ComposeResult:
        yield TitleBar("BAND WÄHLEN")
        yield Static(f"„{self.ssid}“ funkt auf mehreren Bändern – welches untersuchen?",
                     classes="status")
        yield DataTable(id="bands", cursor_type="row")

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Band", "Kanäle", "Hinweis")
        for i, opt in enumerate(self.options):
            chans = ", ".join(str(c["channel"]) for c in opt["cells"])
            table.add_row(opt["label"], chans, opt["note"], key=str(i))
        table.focus()

    def _go(self, key: str | None) -> None:
        if key is None:
            return
        opt = self.options[int(key)]
        self.app.pop_screen()
        self.on_pick(opt["cells"])

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._go(event.row_key.value)

    def action_pick(self) -> None:
        table = self.query_one(DataTable)
        if table.row_count:
            try:
                self._go(table.coordinate_to_cell_key(table.cursor_coordinate)[0].value)
            except Exception:
                pass


def fmt_seen(ts: float | None) -> str:
    if not ts:
        return "–"
    lt = time.localtime(ts)
    today = time.localtime()
    fmt = "%H:%M:%S" if (lt.tm_year, lt.tm_yday) == (today.tm_year, today.tm_yday) else "%d.%m. %H:%M:%S"
    return time.strftime(fmt, lt)


SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
BANDS_CYCLE = ["2,4 GHz", "5 GHz", "Beide Bänder"]


class AllScanScreen(Screen):
    """Rundum-Suche: rotiert über ALLE Netze und sammelt deren Geräte."""

    LEGEND = ("Durchsucht alle Netze reihum. Zeit je Kanal mit +/− einstellbar.\n"
              "Standard 2,4 GHz (dort hängen Kameras). Ergebnis: Geräte mit Netzwerk und Band.")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "locate", "Orten"),
        Binding("plus", "longer", "Länger je Netz"),
        Binding("minus", "shorter", "Kürzer je Netz"),
        Binding("g", "cycle_band", "Band"),
        Binding("space", "toggle_pause", "Pause"),
        Binding("u", "replan", "Netze neu erfassen"),
    ]

    def __init__(self, wifi: WifiService, cam: CamService) -> None:
        super().__init__()
        self.wifi = wifi
        self.cam = cam
        self.band = "2,4 GHz"
        self.dwell = 12.0
        self.net_by_bssid: dict[str, str] = {}
        self.order = StableOrder(3.0)
        self._frame = 0

    def compose(self) -> ComposeResult:
        yield TitleBar("GERÄTE IM WLAN · ALLE NETZE")
        yield Static(id="allinfo", classes="status")
        yield DataTable(id="allstations", cursor_type="row")

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns(
            "Signal", "dBm", "!", "Hersteller", "MAC", "Band", "Netzwerk", "↑ kbit/s",
            "↓ kbit/s", "Gefunden")
        self.cam.dwell = self.dwell
        await self._start()
        self.set_interval(0.2, self.tick)
        self.query_one(DataTable).focus()

    async def on_unmount(self) -> None:
        await self.cam.stop()

    def _plan(self) -> list[dict]:
        cells = []
        self.net_by_bssid = {}
        for t in self.wifi.visible():
            try:
                ch = int(t.info.get("channel"))
            except (TypeError, ValueError):
                continue
            if self.band == "2,4 GHz" and ch > 14:
                continue
            if self.band == "5 GHz" and ch <= 14:
                continue
            cells.append({"channel": ch, "bssid": t.address})
            self.net_by_bssid[t.address] = t.name or "‹versteckt›"
        return cells

    async def _start(self) -> None:
        cells = self._plan()
        if not cells:
            self.cam.error = "keine Netze im gewählten Band gefunden"
            return
        self.cam.dwell = self.dwell
        await self.cam.start(cells)

    def tick(self) -> None:
        self._frame += 1
        self._update_info()
        if self._frame % 5 == 0:  # Tabelle 1×/s, Spinner 5×/s
            self.net_by_bssid.update({t.address: t.name or "‹versteckt›"
                                      for t in self.wifi.visible()})
            self._update_table()

    def _update_info(self) -> None:
        cam = self.cam
        spin = SPINNER[self._frame % len(SPINNER)]
        n_chan = len(cam.channels)
        found = len(cam.devices)
        sus = sum(1 for t in cam.devices.values() if t.info.get("suspect"))
        if cam.paused:
            head = "⏸ PAUSE"
        elif cam._locked is not None:
            head = f"{spin} Ortung · Kanal {cam.current}"
        else:
            head = f"{spin} durchsucht … Kanal {cam.current} von {n_chan}"
        info = (f"{head}  ·  Band {self.band}  ·  {self.dwell:.0f}s je Netz  ·  "
                f"{found} Geräte, {sus} verdächtig")
        if cam.error:
            info += f"  ·  [b red]{cam.error}[/]"
        self.query_one("#allinfo", Static).update(info)

    def _update_table(self) -> None:
        cam = self.cam
        devs = self.order.apply(cam.visible(), key=lambda t: t.info.get("up_peak", 0))
        lb = self.app.logbook
        table = self.query_one(DataTable)
        sel = self._selected()
        table.clear()
        for t in devs:
            i = t.info
            net = self.net_by_bssid.get(i.get("bssid"), "?")
            band = "2,4 GHz" if (i.get("channel") or 0) <= 14 else "5 GHz"
            if t.age < 3:
                lb.see("station", t.address, "", t.vendor, t.rssi, i.get("suspect"))
            table.add_row(signal_bar(t.rssi), f"{t.rssi:.0f}", cam_cell(t), t.vendor or "–",
                          lb.decorate("station", t.address, t.address), band, net,
                          rate_text(i.get("up_kbit", 0), up=True), rate_text(i.get("down_kbit", 0)),
                          fmt_seen(i.get("seen_at")), key=t.address)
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

    def on_screen_resume(self) -> None:
        self.cam.unlock()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._locate(event.row_key.value)

    def action_locate(self) -> None:
        self._locate(self._selected())

    def _locate(self, mac: str | None) -> None:
        if not mac:
            return
        t = self.cam.devices.get(mac)
        ch = t.info.get("channel") if t else None
        if ch:
            self.cam.lock(int(ch))
        self.app.push_screen(LocatorScreen(self.cam.devices, mac, "WLAN-GERÄT",
                                           stale_after=10, trend_window=4, details=details))

    def action_longer(self) -> None:
        self.dwell = min(60.0, self.dwell + 3)
        self.cam.reconfigure(dwell=self.dwell)

    def action_shorter(self) -> None:
        self.dwell = max(5.0, self.dwell - 3)
        self.cam.reconfigure(dwell=self.dwell)

    def action_cycle_band(self) -> None:
        self.band = BANDS_CYCLE[(BANDS_CYCLE.index(self.band) + 1) % len(BANDS_CYCLE)]
        self.run_worker(self._start(), group="replan", exclusive=True)

    def action_replan(self) -> None:
        self.run_worker(self._start(), group="replan", exclusive=True)

    def action_toggle_pause(self) -> None:
        self.cam.paused = not self.cam.paused


class CamStationsScreen(Screen):
    """Schritt 2: alle Geräte im gewählten Netz; Kanäle werden rotiert."""

    LEGEND = ("CAM = Kamera-Hersteller/IoT-Chip oder dauerhafter Upload wie ein Videostream\n"
              "↑ = Gerät sendet  ·  ↓ = Gerät empfängt  ·  nur Kopfdaten, keine Inhalte\n"
              "Kanäle werden reihum belauscht; beim Orten wird der Kanal festgehalten.")
    BINDINGS = [
        Binding("escape", "back", "Zurück"),
        Binding("o", "locate", "Orten"),
        Binding("space", "toggle_pause", "Pause"),
        Binding("s", "toggle_sort", "Sortierung"),
        Binding("N", "note", "Notiz"),
        Binding("asterisk", "favorite", "Favorit"),
    ]

    def __init__(self, cam: CamService, ssid: str, cells: list[dict]) -> None:
        super().__init__()
        self.cam = cam
        self.ssid = ssid
        self.cells = cells
        self.order = StableOrder(3.0)
        self.by_upload = True
        self._frame = 0

    def compose(self) -> ComposeResult:
        chans = ", ".join(str(c["channel"]) for c in self.cells)
        yield TitleBar("GERÄTE IM WLAN · IM NETZ")
        yield Static(f"{self.ssid}  ·  Kanäle {chans}", classes="status")
        yield Static("Starte Mitschnitt …", id="caminfo", classes="status")
        yield DataTable(id="stations", cursor_type="row")

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns(
            "Signal", "dBm", "!", "Hersteller", "MAC", "Kanal", "↑ kbit/s", "↓ kbit/s",
            "Daten", "Gefunden")
        await self.cam.start(self.cells)
        self.set_interval(0.5, self.refresh_table)
        self.query_one(DataTable).focus()

    async def action_back(self) -> None:
        await self.cam.stop()
        self.app.pop_screen()

    def on_screen_resume(self) -> None:
        # zurück von der Ortung → Kanal-Rotation wieder aufnehmen
        self.cam.unlock()

    def refresh_table(self) -> None:
        cam = self.cam
        self._frame += 1
        spin = spinner(self._frame)
        key = (lambda t: t.info.get("up_peak", 0)) if self.by_upload else (lambda t: t.rssi)
        devs = self.order.apply(cam.visible(), key=key)
        sus = sum(1 for t in devs if t.info.get("suspect"))
        if cam.paused:
            state = "⏸ PAUSE"
        elif cam._locked is not None:
            state = f"{spin} Kanal {cam.current} (Ortung)"
        elif cam.rotating:
            state = f"{spin} rotiert · Kanal {cam.current}"
        else:
            state = f"{spin} Kanal {cam.current}"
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
                          lb.decorate("station", t.address, t.address),
                          str(i.get("channel", "?")), rate_text(i.get("up_kbit", 0), up=True),
                          rate_text(i.get("down_kbit", 0)), fmt_bytes(i.get("total", 0)),
                          fmt_seen(i.get("seen_at")), key=t.address)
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
        if not mac:
            return
        t = self.cam.devices.get(mac)
        ch = t.info.get("channel") if t else None
        if ch:
            self.cam.lock(int(ch))  # beim Orten fest auf dem Kanal des Geräts bleiben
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
