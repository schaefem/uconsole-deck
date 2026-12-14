"""Tracker-Warnung: findet Bluetooth-Tracker und schlägt Alarm, wenn einer dir folgt."""

from __future__ import annotations

import time

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from ...locator import LocatorScreen, signal_bar
from ...logbook import fmt_time
from ...logbook_ui import edit_note
from ...tracking import Track
from ...ui import TitleBar
from ..bt_scanner.screens import CAM_STYLE, display_name, security_text
from ..bt_scanner.service import ScanService

ALARM_STYLE = "bold #000000 on #FF4040"


def mmss(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class TrackerScreen(Screen):
    LEGEND = ("Alarm, wenn ein Tracker ohne seinen Besitzer länger als die Alarmzeit in deiner Nähe ist.\n"
              "„getrennt“ = Tracker ist nicht bei seinem Besitzer – typisch für untergeschobene Tracker.\n"
              "Am besten beim Unterwegssein offen lassen (Bahn, Auto, Spaziergang).")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "locate", "Orten"),
        Binding("plus", "longer", "Alarmzeit +"),
        Binding("minus", "shorter", "Alarmzeit −"),
        Binding("N", "note", "Notiz"),
        Binding("c", "reset", "Zurücksetzen"),
    ]

    def __init__(self, service: ScanService, demo: bool = False) -> None:
        super().__init__()
        self.service = service
        self.alarm_after = 20 if demo else 10 * 60  # Sekunden
        self.first: dict[str, float] = {}
        self.alarmed: set[str] = set()
        self.history: dict[str, str] = {}

    def compose(self) -> ComposeResult:
        yield TitleBar("TRACKER-WARNUNG")
        yield Static(id="trkinfo", classes="status")
        yield Static(id="alarm", classes="panel")
        yield DataTable(id="trackers", cursor_type="row")

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns(
            "!", "Signal", "dBm", "Typ", "Status", "In der Nähe seit", "Adressen", "Zuletzt", "Notiz")
        await self.service.start()
        self.set_interval(1.0, self.refresh_view)
        self.query_one(DataTable).focus()

    async def on_unmount(self) -> None:
        await self.service.stop()

    def trackers(self) -> list[Track]:
        return [d for d in self.service.devices.values()
                if d.info.get("tracker") and d.age <= 120]

    def refresh_view(self) -> None:
        now = time.time()
        lb = self.app.logbook
        trs = sorted(self.trackers(), key=lambda t: t.rssi, reverse=True)
        alarms = []
        for t in trs:
            if t.address not in self.first:
                self.first[t.address] = now
                row = lb.db.execute("SELECT first_seen FROM devices WHERE kind='tracker' AND address=?",
                                    (t.address,)).fetchone()
                if row and row[0] and now - row[0] > 1800:
                    self.history[t.address] = f"schon {fmt_time(row[0])} gesehen"
            lb.see("tracker", t.address, t.info["tracker"], t.vendor, t.rssi,
                   "Tracker getrennt vom Besitzer" if t.info.get("tracker_away") else "")
            near = now - self.first[t.address]
            risky = t.info.get("tracker_away") is not False
            if risky and near >= self.alarm_after and t.age < 60:
                alarms.append(t)
                if t.address not in self.alarmed:
                    self.alarmed.add(t.address)
                    msg = f"{t.info['tracker']} folgt dir seit {mmss(near)}"
                    lb.event("tracker", t.address, msg)
                    self.app.bell()
                    self.notify(msg, title="Tracker-Alarm", severity="error", timeout=15)

        box = self.query_one("#alarm", Static)
        if alarms:
            lines = [f"[{ALARM_STYLE}] ALARM [/] {t.info['tracker']} seit {mmss(now - self.first[t.address])} "
                     f"in deiner Nähe ({t.rssi:.0f} dBm) – mit „Orten“ suchen" for t in alarms]
            box.update("\n".join(lines))
        elif trs:
            box.update(f"Kein Alarm. {len(trs)} Tracker in der Nähe – Alarm ab {mmss(self.alarm_after)} "
                       "Begleitung ohne Besitzer.")
        else:
            box.update("Keine Tracker in Reichweite.")
        err = f"  ·  Fehler: {self.service.error}" if self.service.error else ""
        self.query_one("#trkinfo", Static).update(
            f"Wächter läuft  ·  Alarmzeit {mmss(self.alarm_after)}  ·  {len(trs)} Tracker{err}")

        table = self.query_one(DataTable)
        sel = self._selected()
        table.clear()
        for t in trs:
            away = t.info.get("tracker_away")
            status = "getrennt" if away else "beim Besitzer" if away is False else "unbekannt"
            mark = Text("ALARM", style=ALARM_STYLE) if t in alarms else (
                Text("TRK", style=CAM_STYLE) if away is not False else Text(""))
            table.add_row(mark, signal_bar(t.rssi, 8), f"{t.rssi:.0f}", t.info["tracker"], status,
                          mmss(now - self.first[t.address]), str(len(t.info.get("macs", ())) or 1),
                          f"{t.age:.0f}s", lb.note("tracker", t.address) or self.history.get(t.address, ""),
                          key=t.address)
        if sel and any(t.address == sel for t in trs):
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

    def _locate(self, address: str | None) -> None:
        if address:
            self.app.push_screen(LocatorScreen(self.service.devices, address, "TRACKER",
                                               stale_after=15, details=security_text))

    def action_longer(self) -> None:
        self.alarm_after = min(3600, self.alarm_after + (60 if self.alarm_after >= 60 else 10))
        self.refresh_view()

    def action_shorter(self) -> None:
        self.alarm_after = max(10, self.alarm_after - (60 if self.alarm_after > 60 else 10))
        self.refresh_view()

    def action_note(self) -> None:
        addr = self._selected()
        t = self.service.devices.get(addr) if addr else None
        edit_note(self, "tracker", addr, display_name(t) if t else "")

    def action_reset(self) -> None:
        self.first.clear()
        self.alarmed.clear()
        self.refresh_view()
