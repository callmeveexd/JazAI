#!/usr/bin/env bash
# JazAI installer for macOS.
# Run it from an unzipped JazAI release (or a clone of the repository):   bash setup/install-macos.sh
# It copies JazAI into your own account, builds its Python environment, adds a launcher and
# checks that everything imports. It never needs administrator rights and never touches system folders.
#
#   --dry-run         show what would happen and change nothing
#   --yes             answer yes to the questions below
#   --model NAME      model to download (default qwen3.5:2b)
#   --no-model        do not download a model
#   --accept-terms    agree to the terms of use (setup/TERMS.txt) without being asked; only use this once you have read them
#   --install-ollama  offer to install Ollama with Homebrew (brew install ollama)
#   --uninstall       remove JazAI's program and launcher (your memories, settings and models stay)
#   --remove-data     with --uninstall, also remove JazAI's settings, memory and logs (asks you to type DELETE)
# Status: written for macOS 12 and newer (Apple Silicon and Intel). The maintainer has no Mac, so it is untested on real hardware; please report problems.
set -euo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$(cd "$SELF_DIR/.." && pwd)"
DATA="$HOME/Library/Application Support/JazAI"
APP="$DATA/app"
VENV="$DATA/venv"
APPS="$HOME/Applications"
BUNDLE="$APPS/JazAI.app"
MODEL="qwen3.5:2b"
ACCEPT=0; DRY=0; YES=0; UNINSTALL=0; REMOVE_DATA=0; NO_MODEL=0; INSTALL_OLLAMA=0

say() { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
run() { if [ "$DRY" = 1 ]; then say "[dry run] $*"; else "$@"; fi; }
ask() {
  [ "$YES" = 1 ] && return 0
  [ "$DRY" = 1 ] && { say "[dry run] would ask: $1"; return 0; }
  local answer; read -r -p "$1 [y/N] " answer || return 1
  case "$answer" in y|Y|yes|YES) return 0 ;; *) return 1 ;; esac
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --yes) YES=1 ;;
    --model) shift; MODEL="${1:?--model needs a name}" ;;
    --no-model) NO_MODEL=1 ;;
    --accept-terms) ACCEPT=1 ;;
    --install-ollama) INSTALL_OLLAMA=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --remove-data) REMOVE_DATA=1 ;;
    -h|--help) sed -n '2,18p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) say "Unknown option: $1"; exit 2 ;;
  esac
  shift
done

accept_terms() {
  local file="$SOURCE/setup/TERMS.txt" record="$DATA/config/terms-accepted.json" version typed
  if [ "$DRY" = 1 ]; then say "[dry run] you would be asked to read and agree to the terms of use (setup/TERMS.txt)"; return 0; fi
  [ -f "$file" ] || { say "setup/TERMS.txt is missing from this download."; exit 1; }
  version="$(sed -n 's/^Terms version: *\([0-9][0-9]*\).*/\1/p' "$file" | head -n 1)"
  if [ -f "$record" ] && grep -Eq "\"terms_version\": *${version}[,}]" "$record" 2>/dev/null; then
    say "You already agreed to these terms."; return 0
  fi
  if [ "$ACCEPT" != 1 ]; then
    cat "$file"; printf '\n'
    read -r -p "Type AGREE to accept these terms, or press Enter to cancel: " typed || typed=""
    [ "$typed" = "AGREE" ] || { say "You need to agree to the terms of use to install JazAI. Nothing was changed."; exit 1; }
  fi
  mkdir -p "$DATA/config"
  printf '{"terms_version": %s, "accepted": "%s", "accepted_with": "%s"}\n' "$version" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "install script" > "$record"
}

if [ "$UNINSTALL" = 1 ]; then
  step "Removing JazAI's program and launcher"
  run rm -rf "$BUNDLE"
  run rm -rf "$APP" "$APP.new" "$APP.previous" "$VENV"
  if [ "$REMOVE_DATA" = 1 ]; then
    if [ "$DRY" = 1 ]; then say "[dry run] would ask you to type DELETE, then remove $DATA"; else
      read -r -p "This deletes JazAI's memories, settings and logs in $DATA. Type DELETE to continue: " typed
      if [ "$typed" = "DELETE" ]; then rm -rf "$DATA"; say "Removed $DATA."; else say "Kept your data."; fi
    fi
  else
    say "Your memories, settings and models were kept in $DATA."
  fi
  exit 0
fi

step "Checking this download"
for needed in VERSION requirements.txt src/app/ui/chat_app.py; do
  [ -e "$SOURCE/$needed" ] || { say "This does not look like a JazAI folder (missing $needed)."; exit 1; }
done
VERSION="$(tr -d '[:space:]' < "$SOURCE/VERSION")"
say "JazAI $VERSION from $SOURCE"

step "Terms of use"
accept_terms

step "Finding Python 3.10 or newer"
PY=""
for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$(command -v "$candidate")"; break
  fi
done
if [ -z "$PY" ]; then say "Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/macos/ or with Homebrew: brew install python"; exit 1; fi
say "Using $PY ($("$PY" -c 'import sys; print(sys.version.split()[0])'))"
if ! "$PY" -c 'import venv, ensurepip' 2>/dev/null; then
  say "This Python cannot make virtual environments. Install Python from python.org or Homebrew; the Apple command line tools Python is too old."; exit 1
fi

step "Copying JazAI to $APP"
if [ -d "$APP" ]; then
  ask "JazAI is already installed here. Replace the program files? Your data is not touched." || { say "Stopped."; exit 1; }
  run rm -rf "$APP.previous"
  run mv "$APP" "$APP.previous"
fi
run mkdir -p "$DATA"
if [ "$DRY" = 1 ]; then say "[dry run] would copy the program files (without .git)"; else
  mkdir -p "$APP"
  ( cd "$SOURCE" && tar --exclude=.git --exclude=__pycache__ -cf - . ) | ( cd "$APP" && tar -xf - )
fi

step "Building JazAI's Python environment (downloads packages from PyPI; this takes a few minutes)"
run "$PY" -m venv "$VENV"
run "$VENV/bin/python" -m pip install --disable-pip-version-check -r "$APP/requirements.txt"

step "Checking the installation"
if [ "$DRY" = 1 ]; then say "[dry run] would check that PySide6, requests and aiohttp import"; else
  "$VENV/bin/python" -c 'import PySide6, requests, aiohttp; print("Python packages import: ok")'
  "$VENV/bin/python" -m py_compile "$APP/src/app/ui/chat_app.py"
fi


step "Adding the launcher"
run mkdir -p "$APPS"
if [ "$DRY" = 1 ]; then say "[dry run] would write $BUNDLE"; else
  rm -rf "$BUNDLE"
  mkdir -p "$BUNDLE/Contents/MacOS"
  cat > "$BUNDLE/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>JazAI</string>
<key>CFBundleDisplayName</key><string>JazAI</string>
<key>CFBundleIdentifier</key><string>io.github.callmeveexd.jazai</string>
<key>CFBundleExecutable</key><string>JazAI</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>$VERSION</string>
<key>LSMinimumSystemVersion</key><string>12.0</string>
</dict></plist>
PLIST
  cat > "$BUNDLE/Contents/MacOS/JazAI" <<LAUNCH
#!/bin/bash
exec "$VENV/bin/python" "$APP/src/app/ui/chat_app.py" "\$@"
LAUNCH
  chmod +x "$BUNDLE/Contents/MacOS/JazAI"
  say "Launcher: $BUNDLE (find JazAI in your Applications folder inside your home folder)"
fi

step "Ollama (the program that runs the AI model)"
if command -v ollama >/dev/null 2>&1 || [ -x "/Applications/Ollama.app/Contents/Resources/ollama" ]; then
  say "Ollama is installed."
else
  say "Ollama was not found. JazAI needs it to run the model."
  if [ "$INSTALL_OLLAMA" = 1 ] && command -v brew >/dev/null 2>&1; then
    if ask "Install Ollama with Homebrew (brew install ollama)?"; then run brew install ollama; fi
  else
    say "Install it from https://ollama.com/download/mac, or with Homebrew (brew install ollama), then open it once."
  fi
fi

if [ "$NO_MODEL" = 0 ] && command -v ollama >/dev/null 2>&1; then
  step "Model $MODEL"
  if ask "Download the model $MODEL now (about 2 GB)?"; then
    run ollama pull "$MODEL" || say "Could not download it now. Start Ollama, then run: ollama pull $MODEL"
  fi
fi

step "Done"
if [ "$DRY" = 1 ]; then say "Dry run finished. Nothing was changed."; else say "JazAI $VERSION is installed in $DATA."; fi
say "Open JazAI from the Applications folder inside your home folder (or run: open \"$BUNDLE\")."
say "Voice is optional and is not set up by this script (see docs/macos.md)."
