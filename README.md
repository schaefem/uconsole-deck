# uConsole Deck

Modulares Terminal-Multitool im Flipper-Stil für die Clockwork uConsole. Startmenü als Kachel-Raster mit farbigen Icons, Lade-Animationen und dezenten Akzentfarben.

| Modul | Funktion |
|-------|----------|
| **CHK** Raum-Check | Ein Knopf: Bluetooth (20 s), WLAN und – mit Monitor-Stick – Geräte in WLANs auf Kanal 1/6/11 prüfen; Bericht mit Warnungen/Hinweisen, als Datei speicherbar |
| **BT**  Bluetooth-Scanner | BLE-Geräte mit Typ, Hersteller, Adress-Art (◆ fest / ◇ zufällig / ✓ gekoppelt); Ortung; OUI-Abfrage; Sicherheits-Test (GATT-Attribute, Pairing) |
| **TRK** Tracker-Warnung | Erkennt AirTag/Find My, Samsung SmartTag, Google Find My, Tile; Alarm, wenn einer ohne Besitzer länger als die Alarmzeit (Standard 10 min) in der Nähe ist; orten |
| **WLN** WLAN-Scanner | Netze mit Band, Kanal, Verschlüsselung (○ offen / ◐ WEP / ● WPA); Access Points orten |
| **CAM** Kamera-Suche | Einzelnes Netz **oder** „Alle Netze durchsuchen“ (Taste a): rotiert über alle Netze, Verweildauer je Netz einstellbar (+/−), Ergebnisliste mit Gerät, Netzwerk und Band, Ladeanimation. WLAN wählen (nach Namen gruppiert). Bei 2,4+5-GHz-Netzen fragt das Deck, welches Band belauscht werden soll (ein Band = fester Kanal, stabil; „Beide“ wechselt). Die Kanäle des gewählten Bandes werden belauscht; jedes Gerät zeigt Fundkanal und Fundzeit. Kameras (Espressif, Tuya, Hikvision …, dauerhafter Upload) werden markiert und lassen sich orten (dabei wird der Kanal festgehalten). Braucht einen WLAN-Stick mit **Monitor-Modus** (z. B. MT7612U, MT7921AU, AR9271) |
| **SUB** Sub-GHz | Flipper Zero per USB: Band-Hopping 315/433/868/915 MHz, empfangene Signale sammeln (nur Empfang) |
| **SEC** WLAN-Sicherheit | Versteckte Netze aufdecken (Name aus Anmelde-Rahmen) und die Passwortstärke des **eigenen** WLANs prüfen: wartet passiv auf einen Handshake und speichert ihn als .pcap für `aircrack-ng`. Nur Zuhören – kein Deauth, keine Injection. Braucht einen Monitor-Stick |
| **RF**  Sub-GHz (CC1101) | Ohne Flipper über den CC1101 am All-In-One-Board: Spektrum 315/433/868 MHz oder alle Bänder, Max-Hold, Peaks; Lauschen mit Ausschlag-Liste; Sender orten (nur Empfang, experimentell) |
| **LOG** Logbuch | Alle gesehenen Geräte (BT, WLAN, WLAN-Geräte, Tracker, Sub-GHz) mit Zeiten, Sichtungen, bestem Signal; Notizen (eigene Namen), Favoriten ★, Filter, Suche, Ereignisse, CSV-Export |
| **SYS** System | Akku, Adapter, Funkchip-Check (CC1101/nRF24 am All-In-One-Board), Update |

Geplant: GPS, SDR.

## Installation (auf der uConsole)

```bash
curl -fsSLO https://raw.githubusercontent.com/<user>/uconsole-deck/main/install.sh
bash install.sh https://github.com/<user>/uconsole-deck.git
deck            # echte Hardware
deck --demo     # simulierte Geräte, ohne Bluetooth
```

Bei einem privaten Repo stattdessen erst `git clone` (mit Token oder SSH-Key) ausführen
und dann `bash ~/uconsole-deck/install.sh <url>` aufrufen.

## Vollbild

Der Desktop-Starter ruft `deck-launch` auf: unter Wayland mit `foot --fullscreen`, unter X11 mit `xterm -fullscreen`. Schriftgröße dauerhaft: `mkdir -p ~/.config/uconsole-deck && echo SIZE=13 > ~/.config/uconsole-deck/launch.conf` (Standard 13).

## Updates

- **Im Deck:** System → Statuszeile zeigt „UPDATE VERFÜGBAR“ → `u` installieren → `r` neu starten
- **Im Terminal:** `deck --update`

Das Update macht `git pull --ff-only` und führt `pip install -e` nur dann aus, wenn sich
`pyproject.toml` geändert hat (neue Abhängigkeiten).

Der Benutzer muss BLE scannen dürfen. Unter Raspberry Pi OS reicht in der Regel
die Gruppe `bluetooth` (`sudo usermod -aG bluetooth $USER`, danach neu anmelden).

## Bedienung

Überall gilt: **m** öffnet das Menü mit allen Funktionen des aktuellen Bildschirms (mit Icons). Dort mit ↑↓ wählen und Enter ausführen, oder direkt die Taste drücken.

| Ansicht   | Tasten |
|-----------|--------|
| Startmenü | ↑/↓ wählen, Enter öffnen, F5 Hardware neu prüfen, q beenden |
| System    | p auf Updates prüfen, u Update installieren, r Deck neu starten, f Funkchip prüfen |
| BT-Scanner | Enter/o orten, t Sicherheits-Test, Leertaste Pause, h/H Namen aus-/einblenden, s Sortierung, n nur benannte, c leeren |
| WLAN      | Enter/o orten, +/− Scan-Intervall, Leertaste Pause, s Sortierung, u sofort scannen |
| Sub-GHz   | Leertaste Pause, c leeren |
| Ortung    | r Bestwert zurücksetzen, Esc zurück |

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

## Hinweise

- **WLAN** nutzt `nmcli` (ohne Root). Fehlt NetworkManager, wird `iw` verwendet – das braucht Root.
- **Sicherheits-Test** verbindet sich aktiv mit dem Gerät und versucht ein Pairing (danach wieder entfernt) – nur mit eigenen Geräten verwenden.
- **Wiedererkennung (↻n):** Geräte, die ihre Bluetooth-Adresse wechseln (iPhones, Tracker), werden über gleichbleibende Funkmerkmale als dasselbe Gerät weitergeführt.
- **Logbuch-Datei:** `~/.local/share/uconsole-deck/logbook.db` (SQLite). Exporte landen in `~/uconsole-deck-export/`.
- **Notiz/Favorit** geht in BT-, WLAN- und Kamera-Liste mit `N` bzw. `*` (oder über das Menü).
- **Kamera-Markierung (CAM)** in BT- und WLAN-Liste: Offline-Herstellerdatenbank (IEEE-OUI) + typische Kamera-Namen.
- **Kamera-Suche** nutzt den Helfer `/usr/local/lib/uconsole-deck/deck-sniff` (root, per sudo-Regel nur dieses Programm). Er liest nur Kopfdaten (MAC, Größe, Signal), keine Inhalte. Nur zum Prüfen von Räumen nutzen, in denen man sich selbst aufhält.
- **WLAN-Sicherheit** ist bewusst rein passiv: Es werden keine Pakete gesendet, keine Geräte getrennt. Der Passwort-Test ist nur fürs eigene Netz gedacht (Eigentums-Bestätigung) und speichert nach `~/uconsole-deck-export/`.
- **Funkchip-Check** auch im Terminal: `deck --detect-radio`
