"""Scanner-Liste, Ortung und Sicherheits-Test für Bluetooth LE."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import DataTable, Static

from rich.text import Text

from ...locator import LocatorScreen, fmt_dist, signal_bar
from ...tracking import StableOrder, Track
from ...ui import TitleBar, spinner

from ... import vendors
from ...logbook_ui import edit_note, toggle_favorite
from .ident import format_value
from .service import ScanService


def security_symbol(t: Track) -> str:
    """✓ gekoppelt · ◆ feste Adresse (identifizierbar) · ◇ Zufallsadresse"""
    if t.info.get("paired"):
        return "✓"
    if t.info.get("addr_type") == "public":
        return "◆"
    if t.info.get("addr_type") == "random":
        return "◇"
    return " "


CAM_STYLE = "bold #000000 on #FF4040"


def log_kind(t: Track | None) -> str:
    return "tracker" if t is not None and t.info.get("tracker") else "ble"


def display_name(t: Track) -> str:
    if not t.name and t.info.get("tracker"):
        return f"[{t.info['tracker']}]"
    return t.label


def cam_cell(t: Track) -> Text:
    if t.info.get("tracker") and t.info.get("tracker_away") is not False:
        return Text("TRK", style=CAM_STYLE)
    return Text("CAM", style=CAM_STYLE) if t.info.get("suspect") else Text("")


def security_text(t: Track) -> str:
    parts = []
    if t.info.get("paired"):
        parts.append("✓ mit diesem Gerät gekoppelt")
    elif t.info.get("addr_type") == "public":
        parts.append("◆ feste Adresse – dauerhaft identifizierbar")
    elif t.info.get("addr_type") == "random":
        parts.append("◇ Zufallsadresse – Privacy aktiv")
    if t.info.get("oui"):
        parts.append(f"OUI: {t.info['oui']}")
    if t.info.get("suspect"):
        parts.append(f"[{CAM_STYLE}] CAM? [/] {t.info['suspect']}")
    if t.info.get("tracker"):
        away = t.info.get("tracker_away")
        state = " – getrennt vom Besitzer" if away else " – Besitzer in der Nähe" if away is False else ""
        parts.append(f"[{CAM_STYLE}] TRK [/] {t.info['tracker']}{state}")
    if len(t.info.get("macs", ())) > 1:
        parts.append(f"↻ {len(t.info['macs'])} Adressen (aktuell {t.info.get('mac_now')})")
    return "  ·  ".join(parts)


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS = [
        Binding("j,y", "answer(True)", "Ja"),
        Binding("n,escape", "answer(False)", "Nein"),
    ]

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static(self.text)
            yield Static("[b]j[/b] = ja   ·   [b]n[/b] = nein", classes="status")

    def action_answer(self, value: bool) -> None:
        self.dismiss(value)


class ScannerScreen(Screen):
    LEGEND = ("✓ gekoppelt   ◆ feste Adresse (identifizierbar)   ◇ Zufallsadresse\n"
              "CAM = typisch für (versteckte) Kameras  ·  TRK = Tracker (AirTag & Co.)\n"
              "↻n = Gerät hat n-mal die Adresse gewechselt und wurde wiedererkannt")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "locate", "Orten"),
        Binding("t", "probe", "Sicherheits-Test"),
        Binding("space", "toggle_pause", "Pause"),
        Binding("h", "hide", "Name ausblenden"),
        Binding("H", "unhide", "Alle einblenden"),
        Binding("s", "toggle_sort", "Sortierung"),
        Binding("n", "toggle_named", "Nur benannte"),
        Binding("c", "clear", "Leeren"),
        Binding("N", "note", "Notiz"),
        Binding("asterisk", "favorite", "Favorit"),
    ]

    def __init__(self, service: ScanService) -> None:
        super().__init__()
        self.service = service
        self.named_only = False
        self.hidden: set[str] = set()
        self.order = StableOrder(4.0)
        self._frame = 0

    def compose(self) -> ComposeResult:
        yield TitleBar("BLUETOOTH-SCANNER")
        yield Static("Starte Scan …", id="scaninfo", classes="status")
        yield DataTable(id="devices", cursor_type="row")

    async def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Signal", "RSSI", "~Dist", " ", "!", "Name", "Typ", "Hersteller", "Adresse", "Zul.")
        await self.service.start()
        self.set_interval(0.5, self.refresh_table)
        table.focus()

    async def on_unmount(self) -> None:
        await self.service.stop()

    def refresh_table(self) -> None:
        self._frame += 1
        info = self.query_one("#scaninfo", Static)
        if self.service.error:
            info.update(f"[b red]Fehler:[/] {self.service.error}")
            return
        devices = [d for d in self.service.visible(named_only=self.named_only)
                   if not (d.name and d.name in self.hidden)]
        devices = self.order.apply(devices)
        flags = ["▼ stärkste oben" if self.order.descending else "▲ schwächste oben"]
        if self.named_only:
            flags.append("nur benannte")
        if self.hidden:
            flags.append(f"{len(self.hidden)} Namen ausgeblendet")
        lead = "⏸" if self.service.paused else spinner(self._frame)
        if self.service.paused:
            flags.append("[b]PAUSE[/b]")
        info.update(f"{lead} {len(devices)} Geräte  ·  " + "  ·  ".join(flags))

        table = self.query_one(DataTable)
        selected = self._selected_address()
        table.clear()
        lb = self.app.logbook
        for d in devices:
            vendor = d.vendor or vendors.short(d.info.get("oui", ""))
            if d.age < 2:
                sus = d.info.get("suspect") or (
                    "Tracker getrennt vom Besitzer" if d.info.get("tracker_away") else "")
                lb.see(log_kind(d), d.address, d.name or d.info.get("tracker", ""), vendor, d.rssi, sus)
            table.add_row(
                signal_bar(d.rssi), f"{d.rssi:.0f}", fmt_dist(d.distance_m()),
                security_symbol(d), cam_cell(d),
                lb.decorate(log_kind(d), d.address, display_name(d))
                + (f" ↻{len(d.info['macs'])}" if len(d.info.get("macs", ())) > 1 else ""),
                d.info.get("tracker") or d.info.get("category") or "–",
                d.vendor or vendors.short(d.info.get("oui", "")) or "–", d.address,
                f"{d.age:.0f}s", key=d.address,
            )
        if selected and selected in self.service.devices:
            try:
                table.move_cursor(row=table.get_row_index(selected), animate=False)
            except Exception:
                pass

    def _selected_address(self) -> str | None:
        table = self.query_one(DataTable)
        if table.row_count == 0:
            return None
        try:
            key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
            return key.value
        except Exception:
            return None

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._open_locator(event.row_key.value)

    def action_locate(self) -> None:
        self._open_locator(self._selected_address())

    def _open_locator(self, address: str | None) -> None:
        if not address:
            return
        self.app.push_screen(
            LocatorScreen(self.service.devices, address, "BLUETOOTH", details=security_text)
        )

    def action_probe(self) -> None:
        address = self._selected_address()
        if not address:
            return
        track = self.service.devices.get(address)
        name = track.label if track else address

        def go(ok: bool | None) -> None:
            if ok:
                self.app.push_screen(ProbeScreen(self.service, address, name))

        self.app.push_screen(
            ConfirmScreen(
                f"[b]Sicherheits-Test für {name}[/b]\n\n"
                "Verbindet sich mit dem Gerät, liest alle offenen Attribute aus und "
                "versucht ein Pairing (wird danach wieder entfernt).\n"
                "Nur bei [b]eigenen[/b] Geräten durchführen. Starten?"
            ),
            go,
        )

    async def action_toggle_pause(self) -> None:
        if self.service.paused:
            await self.service.resume()
        else:
            await self.service.pause()
        self.refresh_table()

    def action_hide(self) -> None:
        address = self._selected_address()
        track = self.service.devices.get(address) if address else None
        if track and track.name:
            self.hidden.add(track.name)
            self.notify(f"„{track.name}“ ausgeblendet (Menü → Alle einblenden)")
            self.refresh_table()

    def action_unhide(self) -> None:
        self.hidden.clear()
        self.refresh_table()

    def action_toggle_sort(self) -> None:
        self.order.descending = not self.order.descending
        self.order.force()
        self.refresh_table()

    def action_note(self) -> None:
        addr = self._selected_address()
        t = self.service.devices.get(addr) if addr else None
        edit_note(self, log_kind(t), addr, display_name(t) if t else "")

    def action_favorite(self) -> None:
        addr = self._selected_address()
        t = self.service.devices.get(addr) if addr else None
        toggle_favorite(self, log_kind(t), addr, display_name(t) if t else "")
        self.refresh_table()

    def action_toggle_named(self) -> None:
        self.named_only = not self.named_only
        self.refresh_table()

    def action_clear(self) -> None:
        self.service.clear()
        self.refresh_table()


class ProbeScreen(Screen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("d", "details", "Attribut-Details"),
    ]

    def __init__(self, service: ScanService, address: str, name: str) -> None:
        super().__init__()
        self.service = service
        self.address = address
        self.name_ = name
        self.result: dict | None = None

    def compose(self) -> ComposeResult:
        yield TitleBar("SICHERHEITS-TEST")
        yield Static(f"{self.name_}  {self.address}", classes="status")
        yield Static("» Verbinde …", id="summary", classes="panel")
        yield DataTable(id="attrs", cursor_type="row")

    def on_mount(self) -> None:
        self.query_one(DataTable).display = False
        self.run_worker(self._run(), exclusive=True)

    def _progress(self, phase: str) -> None:
        self.query_one("#summary", Static).update(f"» {phase}\n(Scan pausiert …)")

    async def _run(self) -> None:
        res = await self.service.probe(self.address, self._progress)
        self.result = res
        summary = self.query_one("#summary", Static)
        if res["error"] or not res["connected"]:
            summary.update(
                f"[b]Verbindung nicht möglich:[/b] {res['error'] or 'keine Verbindung'}\n"
                "(außer Reichweite, schläft oder lehnt ab)"
            )
            return

        if res["readable_without_auth"]:
            verdict = "[b red]⚠ UNSICHER – Daten ohne Authentifizierung lesbar[/]"
        elif res["pairing"].startswith("ohne Rückfrage"):
            verdict = "[b yellow]⚠ SCHWACH – Pairing ohne Bestätigung möglich[/]"
        else:
            verdict = "[b green]✓ Verbindung verlangt Authentifizierung[/]"
        ident = " · ".join(f"{k}: {v}" for k, v in res["info"].items())
        summary.update(
            f"{verdict}\n"
            f"Pairing: {res['pairing']}  ·  {res['services']} Dienste "
            f"({res['custom_services']} herstellerspez.)  ·  {len(res['attributes'])} Attribute"
            + (f"\n{ident}" if ident else "")
        )

        table = self.query_one(DataTable)
        table.add_columns("Nr", "Dienst", "Merkmal", "Zugriff", "Wert / Status")
        for a in res["attributes"]:
            if a["status"] != "ok":
                val = a["status"]
            elif a["uuid"] == "2a19" and a["value"]:
                val = f"{a['value'][0]} %"
            else:
                val = format_value(a["value"])
            table.add_row(f"A{a['n']}", a["service"], a["name"], a["flags"] or "–", val,
                          key=str(a["n"]))
        table.display = True
        table.focus()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._show(event.row_key.value)

    def action_details(self) -> None:
        table = self.query_one(DataTable)
        if table.row_count:
            self._show(table.coordinate_to_cell_key(table.cursor_coordinate)[0].value)

    def _show(self, key: str) -> None:
        if not self.result:
            return
        n = int(key)
        attr = next((a for a in self.result["attributes"] if a["n"] == n), None)
        if attr:
            self.app.push_screen(AttributeScreen(attr))


class AttributeScreen(ModalScreen):
    BINDINGS = [Binding("escape,enter", "app.pop_screen", "Zurück")]

    def __init__(self, attr: dict) -> None:
        super().__init__()
        self.attr = attr

    def compose(self) -> ComposeResult:
        a = self.attr
        raw = a.get("value")
        if a["status"] != "ok":
            value = f"Kein Wert ({a['status']})"
        elif not raw:
            value = "Wert ist leer"
        else:
            txt = format_value(raw)
            hexstr = raw.hex(" ")
            value = f"Text: {txt if txt != hexstr else '–'}\nHex:  {hexstr}"
        with Vertical(classes="dialog"):
            yield Static(f"[b]ATTRIBUT A{a['n']}[/b]\n")
            yield Static(
                f"Dienst:   {a['service']}\nMerkmal:  {a['name']}\nUUID:     {a['uuid']}\n"
                f"Zugriff:  {a['flags'] or '–'}  (R lesen · W schreiben · N/I Mitteilung)\n"
                f"Status:   {a['status']}\n\n{value}"
            )
            yield Static("Esc = zurück", classes="status")
