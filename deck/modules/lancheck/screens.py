"""LAN-Check: identifiziert, was am anderen Ende eines Ethernet-Kabels hängt.

Steckt man das Kabel in die uConsole (HackerGadgets-Ethernet), hört das Modul
~35 s mit und liest LLDP/CDP (Switch-Name + Port), beobachtete Hosts, Namen und
die Hersteller aus den MAC-Adressen. Optional ein ARP-Sweep im eigenen Netz.
Gedacht fürs saubere Beschriften der Kabel im Serverraum.
"""

from __future__ import annotations

import time

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, ProgressBar, Static

from ... import netid
from ...logbook import EXPORT_DIR
from ...ui import CYAN, GREEN, ORANGE, TitleBar

CAPTURE_SECONDS = 35


class LanCheckScreen(Screen):
    LEGEND = ("Kabel in den Ethernet-Port stecken, dann Mitschnitt starten. LLDP/CDP verrät\n"
              "Switch-Name und Port – ideal fürs Beschriften. s = zusätzlich ARP-Sweep im Netz.")
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Zurück"),
        Binding("r", "recheck", "Neu"),
        Binding("s", "sweep", "Mit ARP-Sweep"),
        Binding("i", "next_iface", "Interface wechseln"),
        Binding("e", "export", "Ins Logbuch/Export"),
    ]

    def __init__(self, demo: bool = False) -> None:
        super().__init__()
        self.demo = demo
        self.ifaces = []
        self.idx = 0
        self.data: dict = {}
        self.done = False

    def compose(self) -> ComposeResult:
        yield TitleBar("LAN-CHECK · KABEL IDENTIFIZIEREN")
        yield Static("", id="iface", classes="status")
        yield Static("Bereit.", id="step", classes="status")
        yield ProgressBar(total=100, show_eta=False, id="progress")
        yield Static("", id="label", classes="panel")
        yield Static("", id="summary", classes="panel")
        yield DataTable(id="hosts", cursor_type="row")

    def on_mount(self) -> None:
        self.query_one(DataTable).add_columns("IP", "MAC", "Hersteller", "Quelle")
        self.ifaces = [type("I", (), {"name": "eth0", "label": "eth0 (Demo)"})()] if self.demo \
            else netid.find_interfaces()
        self._show_iface()
        if self.ifaces:
            self.action_recheck()
        else:
            self._step("Keine kabelgebundene Schnittstelle gefunden.", 0)

    def _show_iface(self) -> None:
        if not self.ifaces:
            self.query_one("#iface", Static).update("[b red]Kein Ethernet-Interface[/]")
            return
        cur = self.ifaces[self.idx]
        more = f"   (i = nächstes, {len(self.ifaces)} gefunden)" if len(self.ifaces) > 1 else ""
        self.query_one("#iface", Static).update(f"Schnittstelle: [b]{cur.label}[/]{more}")

    def _step(self, text: str, pct: float) -> None:
        try:
            self.query_one("#step", Static).update(text)
            self.query_one(ProgressBar).update(progress=pct)
        except Exception:
            pass  # Screen bereits verlassen

    def action_next_iface(self) -> None:
        if len(self.ifaces) > 1:
            self.idx = (self.idx + 1) % len(self.ifaces)
            self._show_iface()
            self.action_recheck()

    def action_recheck(self) -> None:
        self._start(sweep=False)

    def action_sweep(self) -> None:
        self._start(sweep=True)

    def _start(self, sweep: bool) -> None:
        if not self.ifaces:
            return
        self.done = False
        self.data = {}
        self.query_one(DataTable).clear()
        self.query_one("#label", Static).update("")
        self.query_one("#summary", Static).update("")
        self.run_worker(self._run(sweep), exclusive=True, group="lan")

    async def _run(self, sweep: bool) -> None:
        import asyncio

        iface = self.ifaces[self.idx].name
        secs = CAPTURE_SECONDS + (5 if sweep else 0)
        extra = " + ARP-Sweep" if sweep else ""

        async def animate() -> None:
            for i in range(secs):
                self._step(f"Höre an {iface} mit{extra} … {secs - i} s "
                           f"(Switches senden LLDP ~alle 30 s)", i / secs * 97)
                await asyncio.sleep(1)

        anim = asyncio.ensure_future(animate())
        if self.demo:
            await asyncio.sleep(min(4, secs))
            data = netid.demo_result()
        else:
            data = await netid.run(iface, CAPTURE_SECONDS, sweep=sweep)
        anim.cancel()
        self.data = data
        self._show_result(data)

    def _show_result(self, data: dict) -> None:
        self.done = True
        self._step("Fertig.", 100)
        if data.get("error"):
            self.query_one("#label", Static).update(f"[b red]Fehler:[/] {data['error']}")
            return

        suggestion = netid.label_suggestion(data)
        if suggestion:
            self.query_one("#label", Static).update(
                f"[{GREEN}]Label-Vorschlag[/]\n[b]{suggestion}[/]")
        else:
            self.query_one("#label", Static).update(
                "[b]Kein LLDP/CDP empfangen[/] – Gegenstelle meldet sich nicht "
                "(unmanaged Switch oder stilles Gerät). Siehe Hosts unten.")

        self.query_one("#summary", Static).update(self._summary(data))

        table = self.query_one(DataTable)
        hosts = sorted(data.get("hosts", []), key=lambda h: _ipkey(h.get("ip", "")))
        for h in hosts:
            table.add_row(h.get("ip", "–"), h.get("mac", "–"),
                          h.get("vendor") or "–", h.get("src", ""))
        if hosts:
            table.focus()

    def _summary(self, data: dict) -> str:
        link = data.get("link", {})
        parts = [f"[{CYAN}]Link[/]  "]
        if link.get("carrier"):
            spd = link.get("speed") or "?"
            dup = f"/{link['duplex']}" if link.get("duplex") else ""
            parts[0] += f"[b green]verbunden[/] {spd}{dup}"
        else:
            parts[0] += "[b red]kein Kabel/Link[/]"

        nb = data.get("lldp") or data.get("cdp")
        proto = "LLDP" if data.get("lldp") else ("CDP" if data.get("cdp") else "")
        lines = [parts[0]]
        if nb:
            det = [f"[{CYAN}]{proto}[/]"]
            if nb.get("name"):
                det.append(f"Name [b]{nb['name']}[/]")
            if nb.get("port"):
                det.append(f"Port [b]{nb['port']}[/]")
            if nb.get("port_desc"):
                det.append(f"„{nb['port_desc']}“")
            if nb.get("vlan"):
                det.append(f"VLAN {nb['vlan']}")
            if nb.get("mgmt_ip"):
                det.append(f"Mgmt {nb['mgmt_ip']}")
            if nb.get("platform"):
                det.append(nb["platform"])
            lines.append("  ·  ".join(det))
        if data.get("stp_root"):
            lines.append(f"[{CYAN}]STP-Root[/]  {data['stp_root']}")
        names = data.get("names") or []
        if names:
            lines.append(f"[{CYAN}]Namen[/]  " + ", ".join(names[:8]))
        vends = data.get("src_vendors") or []
        if vends:
            lines.append(f"[{CYAN}]Am Kabel aktiv[/]  " + ", ".join(vends[:6]))
        n = len(data.get("hosts", []))
        own = f" · eigene IP {data['own_ip']}" if data.get("own_ip") else ""
        lines.append(f"[dim]{n} Host(s){own} · {time.strftime('%d.%m.%Y %H:%M')}[/]")
        return "\n".join(lines)

    def action_export(self) -> None:
        if not self.done or not self.data or self.data.get("error"):
            self.notify("Noch kein Ergebnis zum Speichern.", severity="warning")
            return
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        path = EXPORT_DIR / f"lancheck-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        lines = ["uConsole Deck – LAN-Check", f"Interface: {self.data.get('iface', '')}",
                 "Label-Vorschlag: " + (netid.label_suggestion(self.data) or "(kein LLDP/CDP)"),
                 "", Text.from_markup(self._summary(self.data)).plain, "", "Hosts:"]
        for h in sorted(self.data.get("hosts", []), key=lambda h: _ipkey(h.get("ip", ""))):
            lines.append(f"  {h.get('ip','–'):15} {h.get('mac','–'):18} "
                         f"{h.get('vendor') or '–'}  [{h.get('src','')}]")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        suggestion = netid.label_suggestion(self.data)
        try:
            self.app.logbook.event("lan", self.data.get("iface", ""),
                                   f"LAN-Check: {suggestion or 'kein LLDP/CDP'}")
        except Exception:
            pass
        self.notify(f"Gespeichert: {path}", timeout=8)


def _ipkey(ip: str) -> tuple:
    try:
        return tuple(int(x) for x in ip.split("."))
    except ValueError:
        return (999,)
