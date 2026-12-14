"""Schnittstelle, die jedes Deck-Modul erfüllt."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from textual.screen import Screen

    from ..app import DeckApp


class DeckModule:
    """Basisklasse für alle Module im Startmenü.

    Ein Modul beschreibt sich selbst (id, name, icon, description, order),
    meldet, ob es gerade nutzbar ist (available) und liefert beim Öffnen
    seinen eigenen Screen (create_screen).
    """

    id: str = ""
    name: str = ""
    icon: str = "???"  # 3 Zeichen, ASCII – rendert in jedem Terminal-Font
    description: str = ""
    order: int = 100

    def available(self, app: "DeckApp") -> tuple[bool, str]:
        """(True, "") wenn nutzbar, sonst (False, Begründung)."""
        return True, ""

    def create_screen(self, app: "DeckApp") -> "Screen":
        raise NotImplementedError
