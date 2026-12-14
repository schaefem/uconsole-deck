"""Scanner-Liste und Ortungsansicht ("heiß/kalt")."""

from __future__ import annotations

import time

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Digits, Footer, Sparkline, Static

from .service import ScanService


def signal_bar(rssi: float, width: int = 10) -> str:
    frac = max(0.0, min(1.0, (rssi + 100) / 70))  # -100 dBm … -30 dBm
    filled = round(frac * width)
    return "█" * filled + "░" * (width - filled)


def fmt_dist(m: float) -> str:
    return f"{m:.1f} m" if m < 10 else f"{m:.0f} m"


class ScannerScreen(Screen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "locate", "Orten"),
        Binding("n", "toggle_named", "Nur benannte"),
        Binding("space", "toggle_freeze", "Einfrieren"),
        Binding("c", "clear", "Leeren"),
    ]

    def __init__(self, service: ScanService) -> None:
        super().__init__()
        self.service = service
        self.named_only = False
        self.frozen = False

    def compose(self) -> ComposeResult:
        yield Static("BLUETOOTH-SCANNER", classes="title")
        yield Static("Starte Scan …", id="scaninfo", classes="status")
        yield DataTable(id="devices", cursor_type="row")
        yield Footer()

    async def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns("Signal", "RSSI", "~Dist", "Name", "Adresse", "Hersteller", "Zul.")
        await self.service.start()
        self.set_interval(0.5, self.refresh_table)
        table.focus()

    async def on_unmount(self) -> None:
        await self.service.stop()

    def refresh_table(self) -> None:
        info = self.query_one("#scaninfo", Static)
        if self.service.error:
            info.update(f"[b red]Fehler:[/] {self.service.error}")
            return
        devices = self.service.visible(named_only=self.named_only)
        flags = []
        if self.named_only:
            flags.append("nur benannte")
        if self.frozen:
            flags.append("EINGEFROREN")
        info.update(
            f"{len(devices)} Geräte in Reichweite"
            + (f"  ·  {', '.join(flags)}" if flags else "")
            + "  ·  Enter/o = orten"
        )
        if self.frozen:
            return

        table = self.query_one(DataTable)
        selected = self._selected_address()
        table.clear()
        for d in devices:
            table.add_row(
                signal_bar(d.rssi),
                f"{d.rssi:.0f}",
                fmt_dist(d.distance_m()),
                d.label,
                d.address,
                d.vendor or "–",
                f"{d.age:.0f}s",
                key=d.address,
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
        if address:
            self.app.push_screen(LocatorScreen(self.service, address))

    def action_toggle_named(self) -> None:
        self.named_only = not self.named_only
        self.refresh_table()

    def action_toggle_freeze(self) -> None:
        self.frozen = not self.frozen
        self.refresh_table()

    def action_clear(self) -> None:
        self.service.clear()
        self.refresh_table()


class LocatorScreen(Screen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("b", "toggle_beep", "Piepser"),
        Binding("r", "reset_peak", "Bestwert neu"),
    ]

    def __init__(self, service: ScanService, address: str) -> None:
        super().__init__()
        self.service = service
        self.address = address
        self.beep = False
        self._last_beep = 0.0
        self._peak: tuple[float, float] | None = None  # (rssi, zeitpunkt)

    def compose(self) -> ComposeResult:
        yield Static("ORTUNG", classes="title")
        yield Static(id="target", classes="status")
        yield Digits("---", id="big")
        yield Static(id="meter")
        yield Static(id="trend")
        yield Sparkline([], id="spark", summary_function=max)
        yield Static(id="peak", classes="status")
        yield Footer()

    def on_mount(self) -> None:
        self.set_interval(0.25, self.tick)
        self.tick()

    def tick(self) -> None:
        dev = self.service.devices.get(self.address)
        target = self.query_one("#target", Static)
        if dev is None:
            target.update(f"{self.address} – noch kein Signal")
            return

        target.update(f"[b]{dev.label}[/b]  {dev.address}  {dev.vendor}")
        self.query_one("#big", Digits).update(f"{dev.rssi:.0f}")
        self.query_one("#meter", Static).update(
            f"{signal_bar(dev.rssi, 40)}  ~{fmt_dist(dev.distance_m())}"
        )

        trend = self.query_one("#trend", Static)
        if dev.age > 5:
            trend.update(f"[b yellow]SIGNAL VERLOREN seit {dev.age:.0f} s[/]")
        else:
            delta = dev.trend(3.0)
            if delta > 2:
                trend.update(f"[b green]▲ WÄRMER[/]  (+{delta:.0f} dB in 3 s)")
            elif delta < -2:
                trend.update(f"[b red]▼ KÄLTER[/]  ({delta:.0f} dB in 3 s)")
            else:
                trend.update("■ GLEICH")

        self.query_one("#spark", Sparkline).data = [v + 100 for _, v in list(dev.history)[-80:]]

        now = time.monotonic()
        if dev.age <= 5 and (self._peak is None or dev.rssi > self._peak[0]):
            self._peak = (dev.rssi, now)
        if self._peak:
            self.query_one("#peak", Static).update(
                f"Bestwert: {self._peak[0]:.0f} dBm (vor {now - self._peak[1]:.0f} s)"
                f"  ·  Piepser {'AN' if self.beep else 'aus'}"
            )

        if self.beep and dev.age <= 5:
            # Geigerzähler: je stärker, desto schneller (2 s … 0,15 s)
            frac = max(0.0, min(1.0, (dev.rssi + 100) / 60))
            if now - self._last_beep >= 2.0 - frac * 1.85:
                self._last_beep = now
                self.app.bell()

    def action_toggle_beep(self) -> None:
        self.beep = not self.beep
        self.tick()

    def action_reset_peak(self) -> None:
        self._peak = None
        self.tick()
