# uConsole Deck

Modulares Terminal-Multitool im Flipper-Stil für die Clockwork uConsole.
Erstes Modul: **Bluetooth-Scanner** mit Ortung per Signalstärke (heiß/kalt).

## Installation (auf der uConsole)

```bash
sudo apt install bluez python3-venv
python3 -m venv ~/.venvs/deck
~/.venvs/deck/bin/pip install -e ./uconsole-deck
~/.venvs/deck/bin/deck          # echte Hardware
~/.venvs/deck/bin/deck --demo   # simulierte Geräte, ohne Bluetooth
```

Der Benutzer muss BLE scannen dürfen. Unter Raspberry Pi OS reicht in der Regel
die Gruppe `bluetooth` (`sudo usermod -aG bluetooth $USER`, danach neu anmelden).

## Bedienung

| Ansicht   | Tasten |
|-----------|--------|
| Startmenü | ↑/↓ wählen, Enter öffnen, F5 Hardware neu prüfen, q beenden |
| Scanner   | Enter/o orten, n nur benannte, Leertaste einfrieren, c leeren, Esc zurück |
| Ortung    | b Piepser (Geigerzähler), r Bestwert zurücksetzen, Esc zurück |

## Eigenes Modul hinzufügen

```python
from deck.modules.base import DeckModule

class MeinModul(DeckModule):
    id, name, icon, order = "mein", "Mein Modul", "ABC", 50
    description = "Was es tut"

    def available(self, app):
        return True, ""           # oder (False, "Begründung")

    def create_screen(self, app):
        return MeinScreen()       # ein textual.screen.Screen
```

Eingebaute Module trägt man in `deck/modules/__init__.py` ein. Externe Pakete
melden sich über den Entry Point `uconsole_deck.modules` an.
