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

if ! groups | grep -qw bluetooth; then
  sudo usermod -aG bluetooth "$USER"
  echo "Zur Gruppe 'bluetooth' hinzugefügt – einmal ab- und wieder anmelden."
fi

echo "Fertig. Start mit:  deck   (Test ohne Hardware: deck --demo)"
