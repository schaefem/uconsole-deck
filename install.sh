#!/usr/bin/env bash
# Einmalige Installation auf der uConsole:
#   bash install.sh https://github.com/<user>/uconsole-deck.git
# Danach Updates per:  deck --update   oder im Deck unter System → u
set -euo pipefail

REPO_URL="${1:-}"   # nur für die Erstinstallation nötig; im vorhandenen Repo leer lassen
DIR="$HOME/uconsole-deck"
VENV="$HOME/.venvs/deck"

# Nur fehlende Pakete installieren. So fasst das Skript dpkg gar nicht erst an,
# wenn alles schon da ist – ein anderweitig kaputtes DKMS-Modul (z. B. aic8800)
# wirft dann auch keinen Fehler mehr.
need=()
for pkg in git bluez python3-venv python3-dev iw foot xterm; do
  dpkg -s "$pkg" >/dev/null 2>&1 || need+=("$pkg")
done
if [ ${#need[@]} -gt 0 ]; then
  echo "Installiere: ${need[*]}"
  sudo apt-get install -y "${need[@]}" \
    || echo "Hinweis: apt meldete einen Fehler (siehe oben) – meist ein anderes Paket. Installation läuft weiter."
fi

# xterm trägt sich sonst als Standard-Terminal ein – LXTerminal wiederherstellen
if [ -x /usr/bin/lxterminal ]; then
  sudo update-alternatives --set x-terminal-emulator /usr/bin/lxterminal >/dev/null 2>&1 || true
fi

if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only
elif [ -n "$REPO_URL" ]; then
  git clone "$REPO_URL" "$DIR"
else
  echo "Fehler: $DIR existiert nicht und keine Repo-URL angegeben." >&2
  echo "Erstinstallation:  bash install.sh https://github.com/<user>/uconsole-deck.git" >&2
  exit 1
fi

python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install -e "$DIR"
# optional: Funkchip-Erkennung am All-In-One-Board (SPI)
"$VENV/bin/pip" install spidev || echo "spidev nicht installiert – Funkchip-Check entfällt"

# Für Flipper Zero (USB-Seriell) und SPI-Zugriff ohne sudo
for g in dialout spi; do
  if getent group "$g" >/dev/null && ! groups | grep -qw "$g"; then
    sudo usermod -aG "$g" "$USER"
  fi
done

mkdir -p "$HOME/.local/bin"
ln -sf "$VENV/bin/deck" "$HOME/.local/bin/deck"
ln -sf "$DIR/scripts/deck-launch" "$HOME/.local/bin/deck-launch"

# ~/.local/bin in den PATH aufnehmen, falls noch nicht vorhanden
if ! grep -qs 'HOME/.local/bin' "$HOME/.bashrc"; then
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
  echo "PATH-Eintrag in ~/.bashrc ergänzt – neues Terminal öffnen oder: source ~/.bashrc"
fi

if ! groups | grep -qw bluetooth; then
  sudo usermod -aG bluetooth "$USER"
fi
echo "Falls neue Gruppen (bluetooth/dialout/spi) dazugekommen sind: einmal ab- und wieder anmelden."

# Kamera-Suche: Monitor-Modus-Helfer als root-eigene Kopie + sudo-Regel nur für dieses Programm
sudo install -d -o root -g root -m 755 /usr/local/lib/uconsole-deck
sudo install -o root -g root -m 755 "$DIR/scripts/deck-sniff" /usr/local/lib/uconsole-deck/deck-sniff
sudo install -o root -g root -m 755 "$DIR/scripts/deck-netid" /usr/local/lib/uconsole-deck/deck-netid
RULE="$(mktemp)"
{
  echo "$USER ALL=(root) NOPASSWD: /usr/local/lib/uconsole-deck/deck-sniff"
  echo "$USER ALL=(root) NOPASSWD: /usr/local/lib/uconsole-deck/deck-netid"
} > "$RULE"
if sudo visudo -cf "$RULE" >/dev/null; then
  sudo install -o root -g root -m 440 "$RULE" /etc/sudoers.d/uconsole-deck
else
  echo "Warnung: sudo-Regeln für die Root-Helfer ungültig – übersprungen."
fi
rm -f "$RULE"

# Starter für Menü und Desktop (mit eigenem Icon)
mkdir -p "$HOME/.local/share/applications" "$HOME/.local/share/icons"
cp "$DIR/assets/uconsole-deck.svg" "$HOME/.local/share/icons/uconsole-deck.svg"
cat > "$HOME/.local/share/applications/uconsole-deck.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=uConsole Deck
Comment=Modulares Terminal-Multitool
Exec=$HOME/.local/bin/deck-launch
Icon=$HOME/.local/share/icons/uconsole-deck.svg
Terminal=false
Categories=Utility;
EOD
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [ -d "$DESKTOP_DIR" ]; then
  cp "$HOME/.local/share/applications/uconsole-deck.desktop" "$DESKTOP_DIR/"
  chmod +x "$DESKTOP_DIR/uconsole-deck.desktop"
  gio set "$DESKTOP_DIR/uconsole-deck.desktop" metadata::trusted true 2>/dev/null || true
fi

echo "Fertig. Start mit:  deck   (Test ohne Hardware: deck --demo)"
