#!/usr/bin/env bash
# Installs JazAI Raz on Raspberry Pi OS Lite (64-bit). Run it on the Pi, as your normal user, from the copied folder.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/jazai-raz"
say() { printf '\n== %s\n' "$1"; }

[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not with sudo."; exit 1; }
[ "$(uname -m)" = "aarch64" ] || { echo "JazAI Raz needs the 64-bit Raspberry Pi OS on a Pi 4 or 5."; exit 1; }
RAM_KB=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
[ "$RAM_KB" -ge 3000000 ] || { echo "JazAI Raz needs a Pi with 4 GB or 8 GB."; exit 1; }
if [ -d "$HERE/src/app" ]; then SRC="$HERE/src"; else SRC="$HERE/../src"; fi
[ -f "$SRC/app/core/companion.py" ] || { echo "JazAI's source is missing: copy the whole JazAI-Raz folder."; exit 1; }
MODEL=qwen3.5:0.8b; [ "$RAM_KB" -lt 6000000 ] || MODEL=qwen3.5:2b

say "Python"
sudo apt-get update
sudo apt-get install -y python3-venv curl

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

say "The model for when your PC is off"
if ! command -v ollama >/dev/null 2>&1; then
  read -r -p "Ollama is not installed. Download and run its official installer from https://ollama.com/install.sh? [y/N] " yes || yes=""
  if [ "${yes,,}" = "y" ]; then
    curl -fsSL https://ollama.com/install.sh | sh || echo "Ollama's installer did not finish."
  fi
fi
if command -v ollama >/dev/null 2>&1; then
  ollama pull "$MODEL" || echo "The model was not downloaded. Later, run: ollama pull $MODEL"
else
  echo "Skipped. Without Ollama, Raz only answers while your PC is on."
fi

say "Starting Raz at boot"
mkdir -p "$HOME/.local/share/jazai-raz"
chmod 700 "$HOME/.local/share/jazai-raz"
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
echo "Access key: $(jazai-raz key)"
echo "Pair your PC:  jazai-raz pair-pc <the PC's address>"
