#!/usr/bin/env bash
# Installs JazAI Raz on Raspberry Pi OS Lite (64-bit). Run it on the Pi, as your normal user, from the copied folder.
# A card made by the JazAI Imager runs it by itself: setup.sh --card FILE, with the choices you made there.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/jazai-raz"
CARD=""; [ "${1:-}" != "--card" ] || CARD="$2"
say() { printf '\n== %s\n' "$1"; }

[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not with sudo."; exit 1; }
[ "$(uname -m)" = "aarch64" ] || { echo "JazAI Raz needs the 64-bit Raspberry Pi OS on a Pi 4 or 5."; exit 1; }
RAM_KB=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
[ "$RAM_KB" -ge 3000000 ] || { echo "JazAI Raz needs a Pi with 4 GB or 8 GB."; exit 1; }
if [ -d "$HERE/src/app" ]; then SRC="$HERE/src"; else SRC="$HERE/../src"; fi
[ -f "$SRC/app/core/companion.py" ] || { echo "JazAI's source is missing: copy the whole JazAI-Raz folder."; exit 1; }

say "Python"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv curl

say "Copying JazAI Raz to $DEST"
mkdir -p "$DEST/src/app"
if [ "$HERE" != "$DEST" ]; then
  # Both are copied in full before either replaces what is there, so a failed copy leaves Raz as it was.
  rm -rf "$DEST/jazai_raz.new" "$DEST/src/app/core.new"
  cp -r "$HERE/jazai_raz" "$DEST/jazai_raz.new"
  cp -r "$SRC/app/core" "$DEST/src/app/core.new"
  rm -rf "$DEST/jazai_raz" "$DEST/src/app/core"
  mv "$DEST/jazai_raz.new" "$DEST/jazai_raz"
  mv "$DEST/src/app/core.new" "$DEST/src/app/core"
fi
python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install --upgrade aiohttp==3.14.5 requests==2.34.2

RAZ="$DEST/venv/bin/python -m jazai_raz"
cd "$DEST"
mkdir -p "$HOME/.local/share/jazai-raz"
chmod 700 "$HOME/.local/share/jazai-raz"
if [ -n "$CARD" ]; then $RAZ import-setup "$CARD"; fi
MODEL="$($RAZ needs-model)"

say "The model on the Pi"
if [ -z "$MODEL" ]; then
  echo "Not needed for what this Raz does."
elif ! command -v ollama >/dev/null 2>&1; then
  if [ -n "$CARD" ]; then yes=y     # agreed to in the Imager, which says so next to the choices that need it
  else read -r -p "Ollama is not installed. Download and run its official installer from https://ollama.com/install.sh? [y/N] " yes || yes=""; fi
  if [ "${yes,,}" = "y" ]; then
    curl -fsSL https://ollama.com/install.sh | sh || echo "Ollama's installer did not finish."
  fi
fi
if [ -z "$MODEL" ]; then :
elif command -v ollama >/dev/null 2>&1; then
  ollama pull "$MODEL" || echo "The model was not downloaded. Later, run: ollama pull $MODEL"
else
  echo "Skipped. Without Ollama, Raz only answers while your PC is on."
fi

say "Starting Raz at boot"
sudo tee /etc/systemd/system/jazai-raz.service >/dev/null <<UNIT
[Unit]
Description=JazAI Raz home base station
After=network-online.target ollama.service
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$DEST
ExecStart=$DEST/venv/bin/python -m jazai_raz run
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=$HOME/.local/share/jazai-raz

[Install]
WantedBy=multi-user.target
UNIT
printf '#!/bin/sh\ncd "%s" && exec "%s/venv/bin/python" -m jazai_raz "$@"\n' "$DEST" "$DEST" | sudo tee /usr/local/bin/jazai-raz >/dev/null
sudo chmod 755 /usr/local/bin/jazai-raz
jazai-raz key >/dev/null      # made before the service starts, so the two cannot each make their own
sudo systemctl daemon-reload
sudo systemctl enable jazai-raz
sudo systemctl restart jazai-raz

ADDRESS=$(hostname -I | awk '{print $1}')
say "Done"
echo "Web page:   http://$ADDRESS:3930"
[ -n "$CARD" ] || echo "Access key: $(jazai-raz key)"       # not into the log of an automatic setup
echo "Pair your PC:  turn on its companion link; Raz finds it and shows a code on the web page (or: jazai-raz pair-pc)"
