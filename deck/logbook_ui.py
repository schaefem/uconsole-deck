"""Gemeinsame Dialoge fürs Logbuch: Notiz eingeben, Favorit setzen."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Static


class InputScreen(ModalScreen[str | None]):
    BINDINGS = [Binding("escape", "cancel", "Abbrechen")]

    def __init__(self, title: str, value: str = "", hint: str = "") -> None:
        super().__init__()
        self.title_ = title
        self.value = value
        self.hint = hint

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static(f"[b]{self.title_}[/b]")
            if self.hint:
                yield Static(self.hint, classes="status")
            yield Input(value=self.value, id="text")
            yield Static("Enter = speichern  ·  Esc = abbrechen  ·  leer = löschen", classes="status")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)

    def action_cancel(self) -> None:
        self.dismiss(None)


def edit_note(screen, kind: str, address: str | None, name: str = "") -> None:
    if not address:
        return
    lb = screen.app.logbook

    def save(text: str | None) -> None:
        if text is not None:
            lb.set_note(kind, address, text, name)
            screen.notify("Notiz gespeichert" if text.strip() else "Notiz gelöscht")

    screen.app.push_screen(
        InputScreen(f"Notiz zu {name or address}", lb.note(kind, address),
                    "z. B. „Nachbars Fernseher“ – erscheint dann statt des Namens"),
        save,
    )


def toggle_favorite(screen, kind: str, address: str | None, name: str = "") -> None:
    if address:
        fav = screen.app.logbook.toggle_favorite(kind, address, name)
        screen.notify("★ Favorit" if fav else "Favorit entfernt")
