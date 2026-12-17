"""Generische Ortungsansicht ("heiß/kalt") für BLE, WLAN usw."""

from __future__ import annotations

import time
from typing import Callable

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Digits, Sparkline, Static

from .ui import TitleBar

from . import vendor_info
from .tracking import Track


def signal_bar(rssi: float, width: int = 10) -> str:
    frac = max(0.0, min(1.0, (rssi + 100) / 70))  # -100 dBm … -30 dBm
    filled = round(frac * width)
    return "█" * filled + "░" * (width - filled)


def fmt_dist(m: float) -> str:
    return f"{m:.1f} m" if m < 10 else f"{m:.0f} m"


def proximity(rssi: float) -> str:
    if rssi >= -50:
        return "SEHR NAH"
    if rssi >= -65:
        return "NAH"
    if rssi >= -80:
        return "MITTEL"
    return "WEIT"


class LocatorScreen(Screen):
    """Zeigt ein Ziel mit großem RSSI-Wert, Trend, Verlauf und Bestwert."""

    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("r", "reset_peak", "Bestwert neu"),
    ]

    def __init__(
        self,
        tracks: dict[str, Track],
        address: str,
        kind: str = "BLUETOOTH",
        stale_after: float = 5.0,
        trend_window: float = 3.0,
        details: Callable[[Track], str] | None = None,
    ) -> None:
        super().__init__()
        self.tracks = tracks
        self.address = address
        self.kind = kind
        self.stale_after = stale_after
        self.trend_window = trend_window
        self.details = details
        self.extra = ""  # z. B. Ergebnis der OUI-Abfrage, von außen setzbar
        self._peak: tuple[float, float] | None = None

    def compose(self) -> ComposeResult:
        yield TitleBar(f"ORTUNG · {self.kind}")
        yield Static(id="target", classes="status")
        yield Static(id="details", classes="status")
        yield Digits("---", id="big")
        yield Static(id="meter")
        yield Static(id="trend")
        yield Sparkline([], id="spark", summary_function=max)
        yield Static(id="peak", classes="status")
        card = Static(id="vendorcard", classes="panel")
        card.border_title = "HERSTELLER"
        yield card

    def on_mount(self) -> None:
        self._show_vendor_local()
        self._load_vendor_online()
        self.set_interval(0.25, self.tick)
        self.tick()

    def _show_vendor_local(self) -> None:
        lines = vendor_info.local_lines(self.address, self._vendor_name())
        lines.append("[#7A4A12]Online-Details werden geladen …[/]")
        self.query_one("#vendorcard", Static).update("\n".join(lines))

    def _vendor_name(self) -> str:
        t = self.tracks.get(self.address)
        return (getattr(t, "vendor", "") or "") if t else ""

    @work(exclusive=True)
    async def _load_vendor_online(self) -> None:
        import asyncio

        info = await asyncio.to_thread(vendor_info.online, self.address)
        lines = vendor_info.local_lines(self.address, self._vendor_name())
        if info is None:
            lines.append("[#7A4A12]Online-Details nicht verfügbar (offline?).[/]")
        else:
            lines += vendor_info.online_lines(info)
        try:
            self.query_one("#vendorcard", Static).update("\n".join(lines))
        except Exception:
            pass  # Screen bereits verlassen

    def tick(self) -> None:
        t = self.tracks.get(self.address)
        target = self.query_one("#target", Static)
        if t is None:
            target.update(f"{self.address} – noch kein Signal")
            return

        target.update(f"[b]{t.label}[/b]  {t.address}  {t.vendor}")
        lines = [self.details(t)] if self.details else []
        if self.extra:
            lines.append(self.extra)
        self.query_one("#details", Static).update("  ·  ".join(x for x in lines if x))
        self.query_one("#big", Digits).update(f"{t.rssi:.0f}")
        self.query_one("#meter", Static).update(
            f"{signal_bar(t.rssi, 40)}  ~{fmt_dist(t.distance_m())}  {proximity(t.rssi)}"
        )

        lost = t.age > self.stale_after
        trend = self.query_one("#trend", Static)
        if lost:
            trend.update(f"[b yellow]SIGNAL VERLOREN seit {t.age:.0f} s[/]")
        else:
            delta = t.trend(self.trend_window)
            w = f"{self.trend_window:.0f} s"
            if delta > 2:
                trend.update(f"[b green]▲ WÄRMER[/]  (+{delta:.0f} dB in {w})")
            elif delta < -2:
                trend.update(f"[b red]▼ KÄLTER[/]  ({delta:.0f} dB in {w})")
            else:
                trend.update("■ GLEICH")

        self.query_one("#spark", Sparkline).data = [v + 100 for _, v in list(t.history)[-80:]]

        now = time.monotonic()
        if not lost and (self._peak is None or t.rssi > self._peak[0]):
            self._peak = (t.rssi, now)
        if self._peak:
            self.query_one("#peak", Static).update(
                f"Bestwert: {self._peak[0]:.0f} dBm (vor {now - self._peak[1]:.0f} s)"
            )

    def action_reset_peak(self) -> None:
        self._peak = None
        self.tick()
