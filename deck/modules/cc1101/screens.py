from __future__ import annotations

import asyncio
import time

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Sparkline, Static

from ...locator import LocatorScreen
from ...tracking import Track
from ...ui import TitleBar
from .driver import CC1101

PRESETS = [
    ("433 MHz (Fernbedienungen, Sensoren)", 430.0e6, 440.0e6, 50e3),
    ("868 MHz (Smart Home, Alarm)", 863.0e6, 870.0e6, 50e3),
    ("315 MHz (Garagentore USA/Asien)", 310.0e6, 320.0e6, 50e3),
    ("Alle Bänder 300–928 MHz", None, None, 250e3),
]
FLOOR, CEIL = -110.0, -30.0
BLOCKS = " ▁▂▃▄▅▆▇█"


def freq_points(lo, hi, step) -> list[float]:
    from .driver import BANDS

    ranges = [(lo, hi)] if lo else BANDS
    pts = []
    for a, b in ranges:
        f = a
        while f <= b:
            pts.append(f)
            f += step
    return pts


def mhz(f: float) -> str:
    return f"{f / 1e6:.3f}"


class Spectrum(Static):
    """Balken-Spektrum aus Blockzeichen (aktuell + Max-Hold)."""

    def render_spectrum(self, freqs, current, maxhold, height=8) -> None:
        width = max(10, self.size.width - 1)
        if not freqs:
            self.update("")
            return
        cols_cur = [FLOOR] * width
        cols_max = [FLOOR] * width
        for i, f in enumerate(freqs):
            c = min(width - 1, int(i / len(freqs) * width))
            cols_cur[c] = max(cols_cur[c], current.get(f, FLOOR))
            cols_max[c] = max(cols_max[c], maxhold.get(f, FLOOR))
        rows = []
        for r in range(height, 0, -1):
            line = []
            for cur, mx in zip(cols_cur, cols_max):
                level = (cur - FLOOR) / (CEIL - FLOOR) * height
                peak = (mx - FLOOR) / (CEIL - FLOOR) * height
                if level >= r:
                    line.append("█")
                elif level > r - 1:
                    line.append(BLOCKS[int((level - (r - 1)) * 8)])
                elif r - 1 < peak <= r:
                    line.append("[dim]▔[/dim]")
                else:
                    line.append(" ")
            rows.append("".join(line))
        lo, hi = freqs[0], freqs[-1]
        axis = f"{mhz(lo)} MHz".ljust(width // 2) + f"{mhz(hi)} MHz".rjust(width - width // 2)
        self.update("\n".join(rows) + "\n" + axis)


class ScanScreen(Screen):
    LEGEND = ("█ = aktuelle Signalstärke  ·  ▔ = Höchstwert seit Start (Max-Hold)\n"
              "Taste eine Fernbedienung o. Ä., dann erscheint ein Peak. Peak wählen → Lauschen/Orten.\n"
              "Nur Empfang – es wird nichts gesendet.")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("l", "listen", "Lauschen"),
        Binding("p", "next_preset", "Frequenzbereich"),
        Binding("c", "clear", "Max-Hold löschen"),
        Binding("space", "toggle_pause", "Pause"),
    ]

    def __init__(self, chip: CC1101) -> None:
        super().__init__()
        self.chip = chip
        self.lock = asyncio.Lock()
        self.preset = 0
        self.current: dict[float, float] = {}
        self.maxhold: dict[float, float] = {}
        self.hits: dict[float, int] = {}
        self.last_hit: dict[float, float] = {}
        self.freqs: list[float] = []
        self.paused = False
        self.error = ""
        self.sweeps = 0

    def compose(self) -> ComposeResult:
        yield TitleBar("SUB-GHZ · CC1101")
        yield Static(id="rfinfo", classes="status")
        yield Spectrum(id="spectrum")
        yield DataTable(id="peaks", cursor_type="row")

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns("Frequenz", "aktuell", "max", "Ausschläge", "zuletzt")
        try:
            await asyncio.to_thread(self.chip.open)
        except Exception as exc:
            self.error = f"CC1101 nicht bereit: {exc}"
        self._set_preset(0)
        self.run_worker(self._sweep_loop(), group="sweep")
        self.set_interval(0.5, self.refresh_view)
        self.query_one(DataTable).focus()

    async def on_unmount(self) -> None:
        await asyncio.to_thread(self.chip.close)

    def _set_preset(self, i: int) -> None:
        self.preset = i
        _, lo, hi, step = PRESETS[i]
        self.freqs = freq_points(lo, hi, step)
        self.action_clear()

    def _sweep(self) -> dict[float, float]:
        return {f: self.chip.measure(f) for f in self.freqs}

    async def _sweep_loop(self) -> None:
        while True:
            if self.error or self.paused:
                await asyncio.sleep(0.5)
                continue
            async with self.lock:
                try:
                    result = await asyncio.to_thread(self._sweep)
                except Exception as exc:
                    self.error = str(exc)
                    continue
            now = time.time()
            noise = sorted(result.values())[len(result) // 2] if result else FLOOR
            self.current = result
            for f, v in result.items():
                self.maxhold[f] = max(self.maxhold.get(f, FLOOR), v)
                if v > noise + 15:
                    self.hits[f] = self.hits.get(f, 0) + 1
                    self.last_hit[f] = now
            self.sweeps += 1
            await asyncio.sleep(0.05)

    def peaks(self, n: int = 10) -> list[float]:
        """Lokale Maxima im Max-Hold, zusammengefasst (±300 kHz)."""
        cand = sorted(self.hits, key=lambda f: self.maxhold.get(f, FLOOR), reverse=True)
        out: list[float] = []
        for f in cand:
            if all(abs(f - g) > 300e3 for g in out):
                out.append(f)
            if len(out) >= n:
                break
        return out

    def refresh_view(self) -> None:
        name = PRESETS[self.preset][0]
        state = "⏸ PAUSE" if self.paused else f"Durchlauf {self.sweeps}"
        info = f"{name}  ·  {len(self.freqs)} Frequenzen  ·  {state}"
        if self.error:
            info += f"  ·  [b red]{self.error}[/]"
        self.query_one("#rfinfo", Static).update(info)
        self.query_one(Spectrum).render_spectrum(self.freqs, self.current, self.maxhold)
        table = self.query_one(DataTable)
        sel = self._selected()
        table.clear()
        now = time.time()
        for f in self.peaks():
            table.add_row(f"{mhz(f)} MHz", f"{self.current.get(f, FLOOR):.0f} dBm",
                          f"{self.maxhold.get(f, FLOOR):.0f} dBm", str(self.hits.get(f, 0)),
                          f"vor {now - self.last_hit.get(f, now):.0f} s", key=str(f))
        if sel:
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
        self._listen(float(event.row_key.value))

    def action_listen(self) -> None:
        sel = self._selected()
        self._listen(float(sel) if sel else 433.92e6)

    def _listen(self, f: float) -> None:
        self.app.push_screen(ListenScreen(self.chip, self.lock, f))

    def action_next_preset(self) -> None:
        self._set_preset((self.preset + 1) % len(PRESETS))

    def action_clear(self) -> None:
        self.maxhold.clear()
        self.hits.clear()
        self.last_hit.clear()

    def action_toggle_pause(self) -> None:
        self.paused = not self.paused


class ListenScreen(Screen):
    LEGEND = ("Lauscht dauerhaft auf einer Frequenz und zählt Funk-Ausschläge.\n"
              "„Orten“: mit der uConsole herumgehen – je stärker, desto näher am Sender.")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("o", "locate", "Orten"),
        Binding("plus", "up", "+25 kHz"),
        Binding("minus", "down", "−25 kHz"),
        Binding("c", "clear", "Leeren"),
    ]

    def __init__(self, chip: CC1101, lock: asyncio.Lock, freq: float) -> None:
        super().__init__()
        self.chip = chip
        self.lock = lock
        self.freq = freq
        self.track = Track(self._key(), name=f"{mhz(freq)} MHz", ref_rssi_1m=-40)
        self.tracks = {self.track.address: self.track}
        self.history: list[float] = []
        self.bursts: list[tuple[float, float, float]] = []  # Start, Dauer, Spitze
        self.noise = -100.0
        self.error = ""

    def _key(self) -> str:
        return f"{mhz(self.freq)} MHz"

    def compose(self) -> ComposeResult:
        yield TitleBar("SUB-GHZ · LAUSCHEN")
        yield Static(id="lsinfo", classes="status")
        yield Sparkline([], id="lsspark", summary_function=max)
        yield DataTable(id="bursts", cursor_type="row")

    async def on_mount(self) -> None:
        self.query_one(DataTable).add_columns("Zeit", "Dauer", "Spitze", "über Rauschen")
        self.run_worker(self._loop(), group="listen")
        self.set_interval(0.25, self.refresh_view)

    def _window(self, seconds: float = 0.25) -> list[float]:
        self.chip.tune(self.freq)
        end = time.monotonic() + seconds
        out = []
        while time.monotonic() < end:
            out.append(self.chip.rssi())
            time.sleep(0.003)
        return out

    async def _loop(self) -> None:
        active_since, peak = None, -200.0
        while True:
            async with self.lock:
                try:
                    samples = await asyncio.to_thread(self._window)
                except Exception as exc:
                    self.error = str(exc)
                    await asyncio.sleep(1)
                    continue
            lo, hi = min(samples), max(samples)
            self.noise += 0.05 * (lo - self.noise)
            self.history.append(hi)
            self.history = self.history[-200:]
            self.track.update(hi, alpha=0.6)
            now = time.time()
            if hi > self.noise + 12:
                if active_since is None:
                    active_since, peak = now, hi
                peak = max(peak, hi)
            elif active_since is not None:
                dur = now - active_since
                self.bursts.insert(0, (active_since, dur, peak))
                self.bursts = self.bursts[:100]
                lb = self.app.logbook
                lb.see("subghz", self._key(), "Funkaktivität", "", peak)
                active_since = None

    def refresh_view(self) -> None:
        state = f"Rauschen {self.noise:.0f} dBm  ·  aktuell {self.track.raw_rssi:.0f} dBm  ·  " \
                f"{len(self.bursts)} Ausschläge"
        if self.error:
            state += f"  ·  [b red]{self.error}[/]"
        self.query_one("#lsinfo", Static).update(f"[b]{mhz(self.freq)} MHz[/b]  ·  {state}")
        self.query_one(Sparkline).data = [v - FLOOR for v in self.history[-120:]] or [0]
        table = self.query_one(DataTable)
        if table.row_count != len(self.bursts):
            table.clear()
            for start, dur, pk in self.bursts:
                table.add_row(time.strftime("%H:%M:%S", time.localtime(start)),
                              f"{dur * 1000:.0f} ms", f"{pk:.0f} dBm", f"+{pk - self.noise:.0f} dB")

    def action_locate(self) -> None:
        self.app.push_screen(LocatorScreen(self.tracks, self.track.address, "SUB-GHZ",
                                           stale_after=30, trend_window=2))

    def _retune(self, delta: float) -> None:
        from .driver import valid

        if valid(self.freq + delta):
            self.freq += delta
            self.track.name = f"{mhz(self.freq)} MHz"
            self.history.clear()

    def action_up(self) -> None:
        self._retune(25e3)

    def action_down(self) -> None:
        self._retune(-25e3)

    def action_clear(self) -> None:
        self.bursts.clear()
        self.query_one(DataTable).clear()
