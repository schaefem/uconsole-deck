"""Launcher: Flipper-artiges Startmenü, das alle Module auflistet."""

from __future__ import annotations

from datetime import datetime

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen, Screen
from textual.widgets import Label, ListItem, ListView, Static

from . import __version__
from .hw import battery_percent
from .logbook import DB_PATH, Logbook
from .modules import DeckModule, discover
from .ui import MenuScreen, TitleBar, menu_entries

ORANGE = "#FF8C1A"

CSS = f"""
Screen {{ background: #000000; color: {ORANGE}; }}
* {{ scrollbar-color: {ORANGE}; scrollbar-color-hover: {ORANGE}; scrollbar-color-active: #FFB060;
     scrollbar-background: #1A0E00; scrollbar-background-hover: #1A0E00; scrollbar-background-active: #1A0E00;
     scrollbar-corner-color: #000000; scrollbar-size: 1 1; }}
.title {{
    height: 1; width: 100%; content-align: center middle;
    background: {ORANGE}; color: #000000; text-style: bold;
}}
.status {{ height: 1; padding: 0 1; color: #C06A10; }}
.panel {{ border: round {ORANGE}; padding: 1 2; height: auto; }}

#menu {{ border: round {ORANGE}; height: 1fr; background: #000000; }}
#menu > ListItem {{ padding: 0 1; height: auto; background: #000000; color: {ORANGE}; }}
#menu > ListItem.-highlight, #menu:focus > ListItem.-highlight {{
    background: {ORANGE}; color: #000000;
}}
#menu > ListItem.unavailable {{ color: #5A3508; }}
#menu > ListItem.unavailable.-highlight {{ background: #5A3508; color: #000000; }}

DataTable {{ height: 1fr; background: #000000; color: {ORANGE}; border: round {ORANGE}; }}
DataTable > .datatable--header {{ background: #1A0E00; color: {ORANGE}; text-style: bold; }}
DataTable > .datatable--cursor {{ background: {ORANGE}; color: #000000; }}

#big {{ width: 100%; text-align: center; color: {ORANGE}; margin: 1 0 0 0; }}
#meter, #trend {{ height: 1; width: 100%; content-align: center middle; }}
#spark, #lsspark {{ height: 5; margin: 1 2; }}
#lsspark > .sparkline--max-color {{ color: {ORANGE}; }}
#lsspark > .sparkline--min-color {{ color: #5A3508; }}
#spectrum {{ height: 10; margin: 1 0 0 0; }}
#spark > .sparkline--max-color {{ color: {ORANGE}; }}
#spark > .sparkline--min-color {{ color: #5A3508; }}

.titlebar {{ height: 1; background: {ORANGE}; }}
.titletext {{ width: 1fr; content-align: center middle; color: #000000; text-style: bold; }}
.menuhint {{ width: auto; color: #3A2000; }}

.menu {{ height: auto; max-height: 95%; border: thick {ORANGE}; background: #0A0500; }}
#tilescroll {{ height: auto; scrollbar-color: {ORANGE}; scrollbar-background: #1A0E00; scrollbar-size-vertical: 1; }}
#tiles {{ height: auto; grid-gutter: 0 1; padding: 1 1 0 1; grid-rows: 7; }}
.tile {{
    height: 7; width: 23; content-align: center middle; text-align: center;
    border: round #5A3508; border-title-color: {ORANGE}; border-title-style: bold;
    color: {ORANGE}; background: #0A0500;
}}
.tile:focus {{ background: {ORANGE}; color: #000000; border: round {ORANGE}; border-title-color: #000000; }}

ModalScreen {{ align: center middle; background: #000000 70%; }}
.dialog {{
    width: 70; height: auto; padding: 1 2;
    border: thick {ORANGE}; background: #0A0500;
}}
#attrs {{ height: 1fr; }}
"""


class ModuleItem(ListItem):
    def __init__(self, module: DeckModule, ok: bool, reason: str) -> None:
        super().__init__(classes="" if ok else "unavailable")
        self.module = module
        self._ok = ok
        self._reason = reason

    def compose(self) -> ComposeResult:
        sub = self.module.description if self._ok else self._reason
        icon = f"{self.module.icon:<3}"
        yield Label(f"[b]\\[{icon}]  {self.module.name}[/b]\n        {sub}")


class LauncherScreen(Screen):
    BINDINGS = [Binding("q", "app.quit", "Beenden"), Binding("f5", "reload", "Hardware neu prüfen")]

    def compose(self) -> ComposeResult:
        yield TitleBar(f"uCONSOLE DECK  v{__version__}")
        yield Static(id="statusbar", classes="status")
        yield ListView(id="menu")

    async def on_mount(self) -> None:
        await self.action_reload()
        self._update_status()
        self.set_interval(5, self._update_status)
        self.run_worker(self._check_updates(), exclusive=True)

    async def _check_updates(self) -> None:
        from . import updater

        try:
            st = await updater.check()
        except Exception:
            return
        self.app.update_available = st.ok and st.behind > 0
        self._update_status()

    async def action_reload(self) -> None:
        menu = self.query_one(ListView)
        await menu.clear()
        for module in self.app.modules:
            ok, reason = module.available(self.app)
            await menu.append(ModuleItem(module, ok, reason))
        menu.index = 0
        menu.focus()

    def on_screen_resume(self) -> None:
        self._update_status()

    def _update_status(self) -> None:
        bat = battery_percent()
        parts = [datetime.now().strftime("%H:%M")]
        if bat is not None:
            parts.append(f"BAT {bat}%")
        if self.app.demo:
            parts.append("DEMO-MODUS")
        if self.app.update_available:
            parts.append("[b]UPDATE VERFÜGBAR → System[/b]")
        self.query_one("#statusbar", Static).update("  ·  ".join(parts))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        if not isinstance(item, ModuleItem):
            return
        ok, reason = item.module.available(self.app)
        if not ok:
            self.notify(reason, severity="warning")
            return
        self.app.push_screen(item.module.create_screen(self.app))


class DeckApp(App):
    CSS = CSS
    TITLE = "uConsole Deck"
    BINDINGS = [Binding("m", "menu", "Menü", show=False)]

    def __init__(self, demo: bool = False) -> None:
        super().__init__()
        self.demo = demo
        self.modules = discover()
        self.restart_requested = False
        self.update_available = False
        try:
            self.logbook = Logbook(None if demo else DB_PATH)
        except Exception:  # z. B. Datei gesperrt – dann eben nur im Speicher
            self.logbook = Logbook(None)

    def on_mount(self) -> None:
        self.set_interval(5, self.logbook.flush)

    def on_unmount(self) -> None:
        try:
            self.logbook.flush()
        except Exception:
            pass

    def get_default_screen(self) -> Screen:
        return LauncherScreen()

    def action_menu(self) -> None:
        screen = self.screen
        if isinstance(screen, ModalScreen):
            return
        entries = menu_entries(screen)
        if not entries:
            return
        try:
            title = screen.query_one(TitleBar)._title
        except Exception:
            title = ""

        def run(action: str | None) -> None:
            if action:
                self.run_worker(self.run_action(action, screen), group="menu")

        self.push_screen(MenuScreen(title, entries, getattr(screen, "LEGEND", "")), run)
