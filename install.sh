#!/usr/bin/env bash
# Einmalige Installation auf der uConsole:
#   bash install.sh https://github.com/<user>/uconsole-deck.git
# Danach Updates per:  deck --update   oder im Deck unter System → u
set -euo pipefail

REPO_URL="${1:?Bitte Repo-URL angeben}"
DIR="$HOME/uconsole-deck"
VENV="$HOME/.venvs/deck"

sudo apt-get install -y git bluez python3-venv

if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only
else
  git clone "$REPO_URL" "$DIR"
fi

python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install -e "$DIR"

mkdir -p "$HOME/.local/bin"
ln -sf "$VENV/bin/deck" "$HOME/.local/bin/deck"

# ~/.local/bin in den PATH aufnehmen, falls noch nicht vorhanden
if ! grep -qs 'HOME/.local/bin' "$HOME/.bashrc"; then
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
  echo "PATH-Eintrag in ~/.bashrc ergänzt – neues Terminal öffnen oder: source ~/.bashrc"
fi

if ! groups | grep -qw bluetooth; then
  sudo usermod -aG bluetooth "$USER"
  echo "Zur Gruppe 'bluetooth' hinzugefügt – einmal ab- und wieder anmelden."
fi

# Starter für Menü und Desktop
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/uconsole-deck.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=uConsole Deck
Comment=Modulares Terminal-Multitool
Exec=x-terminal-emulator -e $VENV/bin/deck
Icon=utilities-terminal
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
