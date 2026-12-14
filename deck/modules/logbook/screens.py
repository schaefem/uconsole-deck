from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from ...logbook import KIND_LABEL, fmt_time
from ...logbook_ui import InputScreen, edit_note, toggle_favorite
from ...ui import TitleBar
from ..bt_scanner.screens import CAM_STYLE, ConfirmScreen

FILTERS = ["alle", "favoriten", "verdächtig", "notizen", "ble", "wifi", "station", "tracker", "subghz"]
FILTER_LABEL = {"alle": "Alle", "favoriten": "★ Favoriten", "verdächtig": "Verdächtig",
                "notizen": "Mit Notiz", **{k: v for k, v in KIND_LABEL.items()}}


class LogbookScreen(Screen):
    LEGEND = "★ Favorit  ·  „…“ = eigene Notiz  ·  CAM/TRK = Verdacht (Kamera/Tracker)"
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("f", "next_filter", "Filter"),
        Binding("slash", "search", "Suchen"),
        Binding("n", "note", "Notiz"),
        Binding("asterisk", "favorite", "Favorit"),
        Binding("v", "toggle_view", "Ereignisse"),
        Binding("e", "export", "CSV-Export"),
        Binding("x", "delete", "Eintrag löschen"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.filter = "alle"
        self.search = ""
        self.show_events = False
        self._rows: dict[str, tuple[str, str, str]] = {}

    def compose(self) -> ComposeResult:
        yield TitleBar("LOGBUCH")
        yield Static(id="lbinfo", classes="status")
        yield DataTable(id="lb", cursor_type="row")

    def on_mount(self) -> None:
        self.call_after_refresh(self.reload)
        self.query_one(DataTable).focus()

    def on_screen_resume(self) -> None:
        self.reload()

    def reload(self) -> None:
        lb = self.app.logbook
        st = lb.stats()
        table = self.query_one(DataTable)
        table.clear(columns=True)
        self._rows.clear()
        if self.show_events:
            table.add_columns("Zeit", "Art", "Adresse", "Ereignis")
            for r in lb.events():
                table.add_row(fmt_time(r["time"]), KIND_LABEL.get(r["kind"], r["kind"] or ""),
                              r["address"] or "", r["text"])
            info = f"Ereignisse: {st['events']}"
        else:
            table.add_columns("", "Art", "Name / Notiz", "Hersteller", "Adresse", "Zuerst",
                              "Zuletzt", "×", "Best", "Verdacht")
            rows = lb.devices(self.filter, self.search)
            for r in rows:
                key = f"{r['kind']}|{r['address']}"
                self._rows[key] = (r["kind"], r["address"], r["name"])
                mark = Text("CAM", style=CAM_STYLE) if r["suspect"] and r["kind"] != "tracker" else (
                    Text("TRK", style=CAM_STYLE) if r["suspect"] else Text(""))
                name = lb.decorate(r["kind"], r["address"], r["name"] or "–")
                table.add_row(mark, KIND_LABEL.get(r["kind"], r["kind"]), name, r["vendor"] or "–",
                              r["address"], fmt_time(r["first_seen"]), fmt_time(r["last_seen"]),
                              str(r["sightings"]),
                              f"{r['best_rssi']:.0f}" if r["best_rssi"] is not None else "–",
                              r["suspect"] or "", key=key)
            info = (f"Filter: {FILTER_LABEL[self.filter]}"
                    + (f"  ·  Suche: „{self.search}“" if self.search else "")
                    + f"  ·  {len(rows)} Einträge  ·  gesamt BT {st['ble']} · WLAN {st['wifi']} · "
                      f"Geräte {st['station']} · Tracker {st['tracker']} · Sub-GHz {st['subghz']}")
        self.query_one("#lbinfo", Static).update(info)

    def _selected(self) -> tuple[str, str, str] | None:
        table = self.query_one(DataTable)
        if self.show_events or not table.row_count:
            return None
        try:
            return self._rows.get(table.coordinate_to_cell_key(table.cursor_coordinate)[0].value)
        except Exception:
            return None

    def action_next_filter(self) -> None:
        self.show_events = False
        self.filter = FILTERS[(FILTERS.index(self.filter) + 1) % len(FILTERS)]
        self.reload()

    def action_search(self) -> None:
        def done(text: str | None) -> None:
            if text is not None:
                self.search = text.strip()
                self.reload()

        self.app.push_screen(InputScreen("Suchen (Name, Adresse, Hersteller, Notiz)", self.search), done)

    def action_note(self) -> None:
        if sel := self._selected():
            edit_note(self, *sel)

    def action_favorite(self) -> None:
        if sel := self._selected():
            toggle_favorite(self, *sel)
            self.reload()

    def action_toggle_view(self) -> None:
        self.show_events = not self.show_events
        self.reload()

    def action_export(self) -> None:
        try:
            path = self.app.logbook.export_csv()
            self.notify(f"Gespeichert: {path}", timeout=8)
        except OSError as exc:
            self.notify(f"Export fehlgeschlagen: {exc}", severity="error")

    def action_delete(self) -> None:
        sel = self._selected()
        if not sel:
            return
        kind, address, name = sel

        def go(ok: bool | None) -> None:
            if ok:
                self.app.logbook.delete(kind, address)
                self.reload()

        self.app.push_screen(ConfirmScreen(f"Eintrag „{name or address}“ aus dem Logbuch löschen?"), go)
