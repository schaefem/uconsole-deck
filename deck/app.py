"""Launcher: Flipper-artiges Startmenü, das alle Module auflistet."""

from __future__ import annotations

from datetime import datetime

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Static

from . import __version__
from .hw import battery_percent
from .logbook import DB_PATH, Logbook
from .modules import DeckModule, discover
from .ui import (CYAN, DIM, GREEN, MenuScreen, ORANGE, TitleBar, menu_entries,
                 module_accent, module_icon, spinner)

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

#applets {{ height: auto; grid-gutter: 0 1; padding: 1 1 0 1; grid-rows: 7; }}
#appletscroll {{ height: 1fr; }}
.applet {{
    height: 7; width: 23; content-align: center middle; text-align: center;
    border: round #5A3508; border-title-color: {ORANGE}; border-title-style: bold;
    background: #0A0500;
}}
.applet:focus {{ border: round {ORANGE}; background: #1A0E00; }}
.applet.unavailable {{ border: round #3A2408; }}
#applethelp {{ height: 2; padding: 0 1; color: #C06A10; }}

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


class AppletTile(Static, can_focus=True):
    """Eine Kachel im Startmenü: farbiges Icon + Name, abgedunkelt wenn nicht nutzbar."""

    def __init__(self, module: DeckModule, ok: bool, reason: str) -> None:
        super().__init__(classes="applet" if ok else "applet unavailable")
        self.module = module
        self.ok = ok
        self.reason = reason
        self.border_title = module.icon.strip()

    def render(self) -> Text:
        icon = module_icon(self.module.id)
        accent = module_accent(self.module.id) if self.ok else DIM
        name_style = "bold " + (ORANGE if self.ok else DIM)
        t = Text(justify="center")
        for line in icon:
            t.append(line + "\n", style=accent)
        t.append(self.module.name, style=name_style)
        return t


class LauncherScreen(Screen):
    BINDINGS = [
        Binding("enter", "open", "Öffnen"),
        Binding("q", "app.quit", "Beenden"),
        Binding("f5", "reload", "Hardware neu prüfen"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._frame = 0
        self.cols = 1

    def compose(self) -> ComposeResult:
        yield TitleBar(f"uCONSOLE DECK  v{__version__}")
        yield Static(id="statusbar", classes="status")
        with VerticalScroll(id="appletscroll"):
            yield Grid(id="applets")
        yield Static(id="applethelp")

    async def on_mount(self) -> None:
        self.cols = max(2, min(5, (self.app.size.width - 4) // 24))
        self.query_one("#applets", Grid).styles.grid_size_columns = self.cols
        await self.action_reload()
        self._update_status()
        self.set_interval(1, self._tick)
        self.run_worker(self._check_updates(), exclusive=True)

    def _tick(self) -> None:
        self._frame += 1
        self._update_status()

    async def _check_updates(self) -> None:
        from . import updater

        try:
            st = await updater.check()
        except Exception:
            return
        self.app.update_available = st.ok and st.behind > 0
        self._update_status()

    async def action_reload(self) -> None:
        grid = self.query_one("#applets", Grid)
        await grid.remove_children()
        tiles = [AppletTile(m, *m.available(self.app)) for m in self.app.modules]
        await grid.mount(*tiles)
        if tiles:
            tiles[0].focus()

    def on_descendant_focus(self, event) -> None:
        tile = event.widget
        if isinstance(tile, AppletTile):
            text = tile.module.description if tile.ok else f"[dim]nicht verfügbar:[/] {tile.reason}"
            self.query_one("#applethelp", Static).update(text)

    def _tiles(self) -> list[AppletTile]:
        return list(self.query(AppletTile))

    def on_key(self, event) -> None:
        moves = {"left": -1, "right": 1, "up": -self.cols, "down": self.cols}
        if event.key in moves:
            event.stop()
            tiles = self._tiles()
            if not tiles:
                return
            cur = tiles.index(self.focused) if self.focused in tiles else 0
            nxt = cur + moves[event.key]
            if 0 <= nxt < len(tiles):
                tiles[nxt].focus()
                tiles[nxt].scroll_visible(animate=False)

    def on_screen_resume(self) -> None:
        self._update_status()

    def _update_status(self) -> None:
        bat = battery_percent()
        parts = [datetime.now().strftime("%H:%M")]
        if bat is not None:
            parts.append(f"BAT {bat}%")
        if self.app.demo:
            parts.append(f"[{CYAN}]DEMO[/]")
        if self.app.update_available:
            parts.append(f"[b {GREEN}]{spinner(self._frame)} UPDATE VERFÜGBAR → System[/]")
        self.query_one("#statusbar", Static).update("   ·   ".join(parts))

    def action_open(self) -> None:
        tile = self.focused
        if not isinstance(tile, AppletTile):
            return
        if not tile.ok:
            self.notify(tile.reason, severity="warning")
            return
        self.app.push_screen(tile.module.create_screen(self.app))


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
