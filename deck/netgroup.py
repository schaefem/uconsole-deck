"""WLAN-Netze nach Namen gruppieren – dasselbe Netz sendet oft auf mehreren
Funkkanälen (2,4 + 5 GHz) mit je eigener BSSID. Für Module, die auf genau einem
Kanal lauschen, lässt der Nutzer danach die konkrete Funkzelle wählen.
"""

from __future__ import annotations

from typing import Callable

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from .locator import signal_bar
from .tracking import Track
from .ui import TitleBar


def is_hidden(t: Track) -> bool:
    return not t.name or t.name == "<versteckt>"


def group_networks(tracks: list[Track], names: dict[str, str] | None = None) -> list[dict]:
    """Gruppiert nach SSID. Versteckte Netze bleiben einzeln (eine Gruppe je BSSID).

    `names` kann aufgedeckte SSIDs (BSSID→Name) beisteuern.
    Jede Gruppe: key (Adresse der stärksten Zelle), ssid, hidden, members (nach
    Signal sortiert), best, bands, suspect.
    """
    names = names or {}
    groups: dict[str, list[Track]] = {}
    for t in tracks:
        name = t.name if not is_hidden(t) else names.get(t.address, "")
        key = f"ssid::{name}" if name else f"hidden::{t.address}"
        groups.setdefault(key, []).append(t)
    out = []
    for key, members in groups.items():
        members.sort(key=lambda m: m.rssi, reverse=True)
        best = members[0]
        hidden = key.startswith("hidden::")
        out.append({
            "key": best.address,
            "ssid": names.get(best.address) or (best.label if not hidden else "‹versteckt›"),
            "hidden": hidden,
            "members": members,
            "best": best,
            "bands": sorted({m.info.get("band", "?") for m in members}),
            "suspect": any(m.info.get("suspect") for m in members),
        })
    return out


class RadioPickerScreen(Screen):
    """Zeigt die einzelnen Funkzellen (Band/Kanal) eines Netznamens zur Auswahl."""

    LEGEND = "Kameras und IoT-Geräte funken meist auf 2,4 GHz – im Zweifel diese Zelle wählen."
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "pick", "Diese Zelle"),
    ]

    def __init__(self, ssid: str, members: list[Track], on_pick: Callable[[Track], None]) -> None:
        super().__init__()
        self.ssid = ssid
        self.members = members
        self.on_pick = on_pick

    def compose(self) -> ComposeResult:
        yield TitleBar("FUNKZELLE WÄHLEN")
        yield Static(f"„{self.ssid}“ sendet auf {len(self.members)} Zellen – welche belauschen?",
                     classes="status")
        yield DataTable(id="radios", cursor_type="row")

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Signal", "dBm", "Band", "Kanal", "BSSID")
        for t in self.members:
            table.add_row(signal_bar(t.rssi), f"{t.rssi:.0f}", t.info.get("band", "?"),
                          str(t.info.get("channel", "?")), t.address, key=t.address)
        table.focus()

    def _selected(self) -> str | None:
        table = self.query_one(DataTable)
        if not table.row_count:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate)[0].value
        except Exception:
            return None

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._go(event.row_key.value)

    def action_pick(self) -> None:
        self._go(self._selected())

    def _go(self, address: str | None) -> None:
        t = next((m for m in self.members if m.address == address), None)
        if t:
            self.on_pick(t)
