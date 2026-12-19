"""Gemeinsame UI-Bausteine: Titelleiste, Menü-Popup (Taste m), Farben, Modul-Icons."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

# ── Farbpalette (Orange dominiert, dezente Akzente) ──
ORANGE = "#FF8C1A"
CYAN = "#5CC8E0"
GREEN = "#5FCF8A"
PURPLE = "#C089E0"
RED = "#FF5555"
GOLD = "#FFC24D"
DIM = "#7A4A12"

# Lade-Spinner (Braille), dreht sich flüssig
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def spinner(frame: int) -> str:
    return SPINNER[frame % len(SPINNER)]


# ── Modul-Icons fürs Startmenü (3 Zeilen) + Akzentfarbe je Modul ──
MODULE_ICONS: dict[str, tuple[str, str, str]] = {
    "roomcheck":  ("╭─────╮", "│ ⌂ ◠ │", "╰──┬──╯"),
    "bt_scanner": (" ╲ ┃   ", " ━╋┫   ", " ╱ ┃   "),
    "trackers":   (" ╲ │ ╱ ", "─ ◎ ─  ", " ╱ │ ╲ "),
    "wifi":       ("  ·⌒·  ", " ⌒⌒⌒⌒ ", "   ●   "),
    "camsearch":  ("▗▄▄▄▄▄▖", "▐ (◉) ▌", "▝▀▀▀▀▀▘"),
    "wlansec":    (" ╭┉┉┉╮ ", " │▐█▌│ ", " ╰───╯ "),
    "subghz":     (" ╲ ┃ ╱ ", "  ━┃━  ", "   ┃   "),
    "lancheck":   ("┌─┲━┱─┐", "│ ┃▚┃ │", "└─┺━┹─┘"),
    "cc1101":     (" ∿ ∿ ∿ ", "∿ ∿ ∿ ∿", " ∿ ∿ ∿ "),
    "gps":        (" ╲  ◦  ", " ◦─⊕─◦ ", "  ◦  ╱ "),
    "sdr":        ("    ▂ ▆", " ▂▄▆█▆ ", "▆█▆▄▂  "),
    "logbook":    ("▞▀▀▀▀▀▚", "▌  ≡  ▐", "▚▄▄▄▄▄▞"),
    "system":     (" ·╶⊙╴· ", "╶⊙╴ ╶⊙╴", " ·╶⊙╴· "),
}
MODULE_ACCENT: dict[str, str] = {
    "roomcheck": GREEN, "bt_scanner": CYAN, "trackers": RED, "wifi": CYAN,
    "camsearch": PURPLE, "wlansec": GOLD, "lancheck": CYAN, "subghz": GREEN, "cc1101": PURPLE,
    "gps": CYAN, "sdr": GREEN, "logbook": ORANGE, "system": CYAN,
}
_FALLBACK_ICON = ("╭─────╮", "│  ·  │", "╰─────╯")


def module_icon(module_id: str) -> tuple[str, str, str]:
    return MODULE_ICONS.get(module_id, _FALLBACK_ICON)


def module_accent(module_id: str) -> str:
    return MODULE_ACCENT.get(module_id, ORANGE)

# Icons: bis zu 4 Zeilen × 11 Zeichen aus Block- und Rahmenzeichen
# (rendern in jedem gängigen Monospace-Font, z. B. DejaVu Sans Mono)
ICONS: dict[str, tuple[str, ...]] = {
    "app.pop_screen": ("    ▄█     ", "  ▄████████", "  ▀████████", "    ▀█     "),
    "app.quit":       ("   ▄ █ ▄   ", "  █  █  █  ", "  █     █  ", "   ▀▄▄▄▀   "),
    "locate":         ("     │     ", "  ╭──┴──╮  ", "──┤ (●) ├──", "  ╰──┬──╯  "),
    "probe":          ("   ╭───╮   ", "   │   │   ", "  ███████  ", "  ███▀███  "),
    "toggle_pause":   ("  ██   ██  ", "  ██   ██  ", "  ██   ██  ", "  ██   ██  "),
    "hide":           (" ╲         ", "  ╲▄▀▀▀▀▄  ", " ▄▀╲(●) ▀▄ ", "   ▀▀╲▀▀▀  "),
    "unhide":         ("           ", "  ▄▀▀▀▀▀▄  ", " ▄▀ (●) ▀▄ ", "  ▀▀▀▀▀▀▀  "),
    "toggle_sort":    ("  ▲  ▆▆▆▆▆ ", "  █  ▅▅▅▅  ", "  █  ▃▃▃   ", "  ▼  ▁▁    "),
    "toggle_named":   ("           ", " ╭───────╮ ", " │ A b c │ ", " ╰───────╯ "),
    "clear":          ("    ▄▄▄    ", " ▀▀▀▀▀▀▀▀▀ ", "  █ █ █ █  ", "  ▀▀▀▀▀▀▀  "),
    "reset_peak":     ("     ▲     ", "    ▟█▙    ", "   ▟███▙   ", "  ▟█████▙  "),
    "faster":         ("           ", " ██▄  ██▄  ", " ████▄████▄", " ██▀  ██▀  "),
    "slower":         ("           ", "  ▄██  ▄██ ", "▄████▄████ ", "  ▀██  ▀██ "),
    "rescan":         ("  ╭─────▶  ", "  │     │  ", "  │     │  ", "  ◀─────╯  "),
    "recheck":        ("  ╭─────▶  ", "  │ ✓   │  ", "  │     │  ", "  ◀─────╯  "),
    "reload":         ("  ╭─────▶  ", "  │     │  ", "  │     │  ", "  ◀─────╯  "),
    "update":         ("    ███    ", "    ███    ", "  ▀█████▀  ", " ▄▄▄▀█▀▄▄▄ "),
    "check":          ("  ▄▀▀▀▄    ", "  █ ? █    ", "  ▀▄▄▄▀▄   ", "       ▀▄  "),
    "restart":        ("   ▄▀▀▀▀▶  ", "  █        ", "  █     █  ", "   ▀▄▄▄▀   "),
    "radio":          ("  ╷╷╷╷╷╷   ", " ┌┴┴┴┴┴┴┐  ", " ┤ ▓▓▓▓ ├  ", " └┬┬┬┬┬┬┘  "),
    "choose":         ("  ▄▄▄▄▄▄▄  ", " █ ((·)) █ ", "  ▀▀▀█▀▀▀  ", "     ▀     "),
    "back":           ("    ▄█     ", "  ▄████████", "  ▀████████", "    ▀█     "),
    "note":           (" ┌──────┐  ", " │ ✎ ── │  ", " │ ──── │  ", " └──────┘  "),
    "favorite":       ("     ▲     ", " ▀▀███▀▀   ", "  ▄█▀█▄    ", "  ▀   ▀    "),
    "next_filter":    (" ▀▀▀▀▀▀▀▀▀ ", "  ▀▀▀▀▀▀▀  ", "    ▀▀▀    ", "     █     "),
    "search":         ("  ▄▀▀▀▄    ", "  █   █    ", "  ▀▄▄▄▀▄   ", "       ▀▄  "),
    "toggle_view":    (" ┌───────┐ ", " │ 12:00 │ ", " │ ───── │ ", " └───────┘ "),
    "export":         (" ┌──────┐  ", " │ CSV  ├─▶", " │      │  ", " └──────┘  "),
    "delete":         ("  ▄▄▄▄▄▄▄  ", "  █ ╲ ╱ █  ", "  █ ╱ ╲ █  ", "  ▀▀▀▀▀▀▀  "),
    "longer":         ("  ▄▀▀▀▄    ", " █  │  █ + ", " █  └─ █   ", "  ▀▄▄▄▀    "),
    "shorter":        ("  ▄▀▀▀▄    ", " █  │  █ − ", " █  └─ █   ", "  ▀▄▄▄▀    "),
    "reset":          ("  ╭─────▶  ", "  │  0  │  ", "  │     │  ", "  ◀─────╯  "),
    "listen":         ("  ▄▀▀▀▄    ", " █     █   ", " █▌   ▐█ )))", " ▀▀   ▀▀   "),
    "next_preset":    ("  │ │ │ │  ", " ─┼─┼─┼─┼─ ", "  │ │ │ │  ", " 315 · 868 "),
    "up":             ("     ▲     ", "    ███    ", "   █████   ", "  +25 kHz  "),
    "down":           ("  −25 kHz  ", "   █████   ", "    ███    ", "     ▼     "),
    "test":           (" ┌──────┐  ", " │ •••• │  ", " │ ○━━━ │  ", " └──────┘ ?"),
    "toggle_band":    ("  2.4 5.0  ", " ┌──┐┌──┐  ", " │▓▓││  │  ", " └──┘└──┘  "),
    "scan_all":       (" ▞▚▞▚▞▚▞▚  ", " ▚ ((•)) ▞ ", " ▞ search ▚ ", " ▚▞▚▞▚▞▚▞  "),
    "cycle_band":    ("  2.4 5.0  ", " ┌──┐┌──┐  ", " │▓▓││▓▓│ ↻", " └──┘└──┘  "),
    "replan":         ("  ╭─────▶  ", "  │ ▞▚  │  ", "  │     │  ", "  ◀─────╯  "),
    "details":        (" ┌───────┐ ", " │ ▬▬▬▬  │ ", " │ ▬▬▬   │ ", " └───────┘ "),
}
FALLBACK = ("  ╭─────╮  ", "  │  ?  │  ", "  │     │  ", "  ╰─────╯  ")

# Längere Erklärung je Aktion (optional)
HELP: dict[str, str] = {
    "app.pop_screen": "eine Ebene zurück",
    "app.quit": "uConsole Deck beenden",
    "locate": "gewähltes Ziel per Signalstärke suchen",
    "probe": "Dienste/Attribute lesen, Pairing prüfen",
    "toggle_pause": "Scan anhalten / fortsetzen",
    "hide": "alle Geräte mit diesem Namen ausblenden",
    "unhide": "ausgeblendete Namen wieder zeigen",
    "toggle_sort": "stärkste oben / schwächste oben",
    "toggle_named": "nur Geräte mit Namen zeigen",
    "clear": "Liste leeren",
    "reset_peak": "Bestwert zurücksetzen",
    "faster": "WLAN-Scan häufiger",
    "slower": "WLAN-Scan seltener",
    "rescan": "sofort neu scannen",
    "reload": "Hardware neu prüfen",
    "update": "neuen Stand holen und installieren",
    "check": "auf GitHub nach Updates schauen",
    "restart": "Deck neu starten",
    "radio": "CC1101 / nRF24 am SPI erkennen",
    "details": "Attribut im Detail anzeigen",
    "note": "eigene Notiz/Name zum Gerät",
    "test": "Passwortstärke des eigenen WLANs prüfen",
    "toggle_band": "nur 2,4 GHz oder auch 5 GHz belauschen",
    "listen": "auf dieser Frequenz lauschen und Ausschläge zählen",
    "next_preset": "433 / 868 / 315 MHz / alle Bänder",
    "up": "Frequenz um 25 kHz erhöhen",
    "down": "Frequenz um 25 kHz senken",
    "longer": "Alarm erst später auslösen",
    "shorter": "Alarm früher auslösen",
    "reset": "Zeiten und Alarme zurücksetzen",
    "recheck": "Raum-Check noch einmal starten",
    "favorite": "als Favorit markieren (★)",
    "next_filter": "Alle / Favoriten / Verdächtig / Notizen / Art",
    "search": "nach Name, Adresse, Hersteller, Notiz suchen",
    "toggle_view": "zwischen Geräten und Ereignissen wechseln",
    "export": "als Datei speichern (~/uconsole-deck-export)",
    "delete": "Eintrag aus dem Logbuch löschen",
    "choose": "Geräte in diesem WLAN anzeigen",
    "back": "eine Ebene zurück",
}

KEY_NAMES = {"escape": "Esc", "space": "Leer", "plus": "+", "minus": "-", "enter": "Enter",
             "asterisk": "*", "slash": "/"}


def key_label(key: str) -> str:
    first = key.split(",")[0]
    return KEY_NAMES.get(first, first.upper() if len(first) > 1 else first)


class TitleBar(Horizontal):
    """Orange Titelzeile mit dezentem Hinweis auf das Menü."""

    def __init__(self, title: str) -> None:
        super().__init__(classes="titlebar")
        self._title = title

    def compose(self) -> ComposeResult:
        yield Static(self._title, classes="titletext")
        yield Static("m Menü ", classes="menuhint")


def menu_entries(screen) -> list[tuple[str, str, str]]:
    """(Taste, Aktion, Beschriftung) aus den BINDINGS des Screens."""
    out = []
    for b in getattr(type(screen), "BINDINGS", []):
        if isinstance(b, Binding) and b.action not in ("menu",):
            out.append((b.key, b.action, b.description or b.action))
    return out


class Tile(Static, can_focus=True):
    """Eine Kachel im Menü: Icon, Beschriftung, Taste im Rahmen."""

    def __init__(self, key: str, action: str, label: str) -> None:
        icon = list(ICONS.get(action, FALLBACK))
        icon = [""] * (4 - len(icon)) + icon
        super().__init__("\n".join(icon) + f"\n{label}", classes="tile", markup=False)
        self.key = key
        self.action = action
        self.label = label
        self.border_title = key_label(key)


class MenuScreen(ModalScreen[str | None]):
    """Kachel-Popup mit allen Funktionen des aktuellen Bildschirms."""

    BINDINGS = [Binding("escape,m", "close", "Schließen")]

    def __init__(self, title: str, entries: list[tuple[str, str, str]], legend: str = "") -> None:
        super().__init__()
        self.title_ = title
        # "Zurück" ans Ende, damit die erste Kachel eine echte Funktion ist
        self.entries = sorted(entries, key=lambda e: e[1] in ("app.pop_screen", "back"))
        self.legend = legend
        self.keymap: dict[str, str] = {}
        for key, action, _ in self.entries:
            for k in key.split(","):
                self.keymap[k] = action
        self.cols = 1

    def compose(self) -> ComposeResult:
        width = self.app.size.width
        self.cols = max(1, min(4, len(self.entries), (width - 6) // 24))
        with Vertical(classes="menu") as box:
            box.styles.width = max(self.cols * 24 + 6, 52)
            yield Static(f"MENÜ · {self.title_}", classes="title")
            # Passt nicht alles aufs Display, wird der Kachelbereich scrollbar
            scroll = VerticalScroll(id="tilescroll")
            scroll.styles.max_height = max(8, self.app.size.height - 9)
            with scroll:
                grid = Grid(id="tiles")
                grid.styles.grid_size_columns = self.cols
                with grid:
                    for key, action, label in self.entries:
                        yield Tile(key, action, label)
            yield Static("", id="tilehelp", classes="status")
            if self.legend:
                yield Static(self.legend, classes="legend")
            yield Static("Pfeile wählen · Enter ausführen · Taste direkt · Esc/m schließen",
                         classes="status")

    def on_mount(self) -> None:
        tiles = list(self.query(Tile))
        if tiles:
            tiles[0].focus()

    def on_descendant_focus(self, event) -> None:
        if isinstance(event.widget, Tile):
            self.query_one("#tilehelp", Static).update(HELP.get(event.widget.action, ""))
            event.widget.scroll_visible(animate=False)

    def _move(self, delta: int) -> None:
        tiles = list(self.query(Tile))
        if not tiles:
            return
        cur = tiles.index(self.focused) if self.focused in tiles else 0
        nxt = cur + delta
        if 0 <= nxt < len(tiles):
            tiles[nxt].focus()

    def on_key(self, event) -> None:
        moves = {"left": -1, "right": 1, "up": -self.cols, "down": self.cols}
        if event.key in moves:
            event.stop()
            self._move(moves[event.key])
        elif event.key == "enter":
            event.stop()
            if isinstance(self.focused, Tile):
                self.dismiss(self.focused.action)
        elif event.key in self.keymap and event.key != "escape":
            event.stop()
            self.dismiss(self.keymap[event.key])

    def on_click(self, event) -> None:
        if isinstance(event.widget, Tile):
            self.dismiss(event.widget.action)

    def action_close(self) -> None:
        self.dismiss(None)
