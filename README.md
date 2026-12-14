# uConsole Deck

Modulares Terminal-Multitool im Flipper-Stil für die Clockwork uConsole.
Erstes Modul: **Bluetooth-Scanner** mit Ortung per Signalstärke (heiß/kalt).

## Installation (auf der uConsole)

```bash
curl -fsSLO https://raw.githubusercontent.com/<user>/uconsole-deck/main/install.sh
bash install.sh https://github.com/<user>/uconsole-deck.git
deck            # echte Hardware
deck --demo     # simulierte Geräte, ohne Bluetooth
```

Bei einem privaten Repo stattdessen erst `git clone` (mit Token oder SSH-Key) ausführen
und dann `bash ~/uconsole-deck/install.sh <url>` aufrufen.

## Updates

- **Im Deck:** System → Statuszeile zeigt „UPDATE VERFÜGBAR“ → `u` installieren → `r` neu starten
- **Im Terminal:** `deck --update`

Das Update macht `git pull --ff-only` und führt `pip install -e` nur dann aus, wenn sich
`pyproject.toml` geändert hat (neue Abhängigkeiten).

Der Benutzer muss BLE scannen dürfen. Unter Raspberry Pi OS reicht in der Regel
die Gruppe `bluetooth` (`sudo usermod -aG bluetooth $USER`, danach neu anmelden).

## Bedienung

| Ansicht   | Tasten |
|-----------|--------|
| Startmenü | ↑/↓ wählen, Enter öffnen, F5 Hardware neu prüfen, q beenden |
| System    | p auf Updates prüfen, u Update installieren, r Deck neu starten, Esc zurück |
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
