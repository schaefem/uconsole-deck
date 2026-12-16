"""Raum-Check: prüft nacheinander Bluetooth, WLAN und (falls möglich) Geräte in WLANs."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, ProgressBar, Static

from ...logbook import EXPORT_DIR
from ...ui import TitleBar
from ..bt_scanner.screens import CAM_STYLE, display_name

BT_SECONDS = 20
CAM_CHANNELS = (1, 6, 11)
CAM_SECONDS = 10


@dataclass
class Finding:
    level: int  # 2 = Warnung, 1 = Hinweis
    kind: str
    name: str
    address: str
    reason: str
    rssi: float


class RoomCheckScreen(Screen):
    LEGEND = ("WARNUNG = Kamera-/Tracker-Verdacht in der Nähe  ·  Hinweis = auffällig, meist harmlos\n"
              "Verdächtiges anschließend im passenden Modul orten (BT-Scanner, WLAN, Kamera-Suche).")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("r", "recheck", "Neu prüfen"),
        Binding("e", "export", "Bericht speichern"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.findings: list[Finding] = []
        self.summary = ""
        self.done = False

    def compose(self) -> ComposeResult:
        yield TitleBar("RAUM-CHECK")
        yield Static("Bereite vor …", id="step", classes="status")
        yield ProgressBar(total=100, show_eta=False, id="progress")
        yield Static("", id="summary", classes="panel")
        yield DataTable(id="findings", cursor_type="row")

    def on_mount(self) -> None:
        self.query_one(DataTable).add_columns("", "Art", "Gerät", "Adresse", "dBm", "Grund")
        self.action_recheck()

    def action_recheck(self) -> None:
        self.findings.clear()
        self.done = False
        self.query_one(DataTable).clear()
        self.query_one("#summary", Static).update("")
        self.run_worker(self._run(), exclusive=True, group="check")

    def _step(self, text: str, pct: float) -> None:
        self.query_one("#step", Static).update(text)
        self.query_one(ProgressBar).update(progress=pct)

    async def _run(self) -> None:
        app = self.app
        demo = app.demo
        lb = app.logbook
        from ...monitor import helper_ready, monitor_adapter
        from ..bt_scanner.service import create_service
        from ..camsearch.service import CamService, DemoCamService
        from ..wifi.service import DemoWifiService, WifiService

        # 1) Bluetooth
        bt = create_service(demo=demo)
        await bt.start()
        for i in range(BT_SECONDS):
            self._step(f"1/3 Bluetooth wird abgehört … {BT_SECONDS - i} s", i / BT_SECONDS * 35)
            await asyncio.sleep(1)
        await bt.stop()
        n_bt = len(bt.devices)
        for d in bt.devices.values():
            if d.info.get("tracker") and d.info.get("tracker_away") is not False:
                self.findings.append(Finding(2, "Tracker", display_name(d), d.address,
                                             f"{d.info['tracker']} ohne Besitzer in der Nähe", d.rssi))
            elif d.info.get("suspect"):
                self.findings.append(Finding(2, "BT", display_name(d), d.address,
                                             d.info["suspect"], d.rssi))
            elif d.info.get("tracker"):
                self.findings.append(Finding(1, "Tracker", display_name(d), d.address,
                                             f"{d.info['tracker']} beim Besitzer", d.rssi))
        if bt.error:
            self.findings.append(Finding(1, "BT", "Bluetooth", "", f"Fehler: {bt.error}", -100))

        # 2) WLAN
        self._step("2/3 WLAN-Netze werden gesucht …", 40)
        wifi = DemoWifiService() if demo else WifiService()
        if demo:
            await wifi.start()
            await asyncio.sleep(1.5)
            await wifi.stop()
        else:
            await wifi.scan_once()
            await asyncio.sleep(2)
            await wifi.scan_once()
        nets = list(wifi.devices.values())
        for t in nets:
            if t.info.get("suspect"):
                self.findings.append(Finding(2, "WLAN", t.label, t.address, t.info["suspect"], t.rssi))
            elif t.info.get("auth") == "offen" and t.rssi > -70:
                self.findings.append(Finding(1, "WLAN", t.label, t.address,
                                             "offenes WLAN in der Nähe (unverschlüsselt)", t.rssi))
        if wifi.error:
            self.findings.append(Finding(1, "WLAN", "WLAN", "", f"Fehler: {wifi.error}", -100))

        # 3) Geräte in WLANs (Monitor-Modus)
        n_sta = 0
        phy = None if demo else monitor_adapter()
        if demo or (phy and helper_ready()):
            cam = DemoCamService(None) if demo else CamService(phy)
            seen = {}
            for k, ch in enumerate(CAM_CHANNELS):
                await cam.start([{"channel": ch, "bssid": ""}])
                for i in range(CAM_SECONDS):
                    self._step(f"3/3 Geräte in WLANs auf Kanal {ch} … {CAM_SECONDS - i} s",
                               50 + (k * CAM_SECONDS + i) / (len(CAM_CHANNELS) * CAM_SECONDS) * 48)
                    await asyncio.sleep(1)
                seen.update(cam.devices)
                await cam.stop()
                if demo:
                    break  # im Demo reicht ein Kanal
            n_sta = len(seen)
            for t in seen.values():
                if t.info.get("suspect"):
                    self.findings.append(Finding(2, "WLAN-Gerät", t.vendor or "?", t.address,
                                                 t.info["suspect"], t.rssi))
            cam_note = f"{n_sta} Geräte in WLANs geprüft"
        else:
            cam_note = "Geräte in WLANs nicht geprüft (kein Stick mit Monitor-Modus)"

        # Ergebnis
        self.findings.sort(key=lambda f: (-f.level, -f.rssi))
        warn = sum(1 for f in self.findings if f.level == 2)
        hint = len(self.findings) - warn
        verdict = (f"[{CAM_STYLE}] {warn} WARNUNG{'EN' if warn != 1 else ''} [/]" if warn
                   else "[b green]✓ Nichts Verdächtiges gefunden[/]")
        self.summary = (f"{verdict}   {hint} Hinweis{'e' if hint != 1 else ''}\n"
                        f"Geprüft: {n_bt} Bluetooth-Geräte · {len(nets)} WLANs · {cam_note}\n"
                        f"{time.strftime('%d.%m.%Y %H:%M')}")
        self.query_one("#summary", Static).update(self.summary)
        self._step("Fertig.", 100)
        table = self.query_one(DataTable)
        for f in self.findings:
            mark = Text("WARNUNG", style=CAM_STYLE) if f.level == 2 else Text("Hinweis")
            table.add_row(mark, f.kind, f.name, f.address, f"{f.rssi:.0f}" if f.rssi > -100 else "–",
                          f.reason)
        lb.event("", "", f"Raum-Check: {warn} Warnungen, {hint} Hinweise "
                         f"({n_bt} BT, {len(nets)} WLAN, {n_sta} WLAN-Geräte)")
        for f in self.findings:
            if f.level == 2:
                lb.event("", f.address, f"Raum-Check-Warnung ({f.kind}): {f.name} – {f.reason}")
        self.done = True
        table.focus()

    def action_export(self) -> None:
        if not self.done:
            self.notify("Der Check läuft noch.", severity="warning")
            return
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        path = EXPORT_DIR / f"raumcheck-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        plain = Text.from_markup(self.summary).plain
        lines = ["uConsole Deck – Raum-Check", plain, ""]
        for f in self.findings:
            lines.append(f"{'WARNUNG' if f.level == 2 else 'Hinweis'}\t{f.kind}\t{f.name}\t"
                         f"{f.address}\t{f.rssi:.0f} dBm\t{f.reason}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.notify(f"Gespeichert: {path}", timeout=8)
