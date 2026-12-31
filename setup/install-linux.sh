#!/usr/bin/env bash
# JazAI installer for Linux.
# Run it from an unzipped JazAI release (or a clone of the repository):   bash setup/install-linux.sh
# It copies JazAI into your own account, builds its Python environment, adds a launcher and
# checks that everything imports. It never needs administrator rights and never touches system folders.
#
#   --dry-run         show what would happen and change nothing
#   --yes             answer yes to the questions below
#   --model NAME      model to download (default qwen3.5:2b)
#   --no-model        do not download a model
#   --accept-terms    agree to the terms of use (setup/TERMS.txt) without being asked; only use this once you have read them
#   --install-ollama  offer to install Ollama with its official installer (asks for your password)
#   --uninstall       remove JazAI's program and launcher (your memories, settings and models stay)
#   --remove-data     with --uninstall, also remove JazAI's settings, memory and logs (asks you to type DELETE)
# Status: written for common desktop distributions (Ubuntu, Debian, Fedora, Arch). It has not been run on every one; please report problems.
set -euo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$(cd "$SELF_DIR/.." && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/JazAI"
APP="$DATA/app"
VENV="$DATA/venv"
BIN="$HOME/.local/bin"
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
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
  run rm -f "$BIN/jazai" "$DESKTOP_DIR/jazai.desktop"
  run rm -rf "$APP" "$APP.new" "$APP.previous" "$APP.swap" "$DATA"/app.trash-* "$VENV"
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

step "Finding Python 3.11 or newer"
PY=""
for candidate in python3.14 python3.13 python3.12 python3.11 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    PY="$(command -v "$candidate")"; break
  fi
done
if [ -z "$PY" ]; then say "Python 3.11 or newer was not found. Install it with your package manager (for example: sudo apt install python3 python3-venv)."; exit 1; fi
say "Using $PY ($("$PY" -c 'import sys; print(sys.version.split()[0])'))"
if ! "$PY" -c 'import venv, ensurepip' 2>/dev/null; then
  say "This Python cannot make virtual environments. On Debian or Ubuntu run: sudo apt install python3-venv"; exit 1
fi

# The new copy is made and checked beside the installed one, which is only moved aside once all of that has worked.
NEW="$APP.new"
keep_old() {
  rm -rf "$NEW"
  if [ -f "$APP/requirements.txt" ] && [ -x "$VENV/bin/python" ]; then
    say "Putting the installed version's Python packages back."
    "$VENV/bin/python" -m pip install --disable-pip-version-check -r "$APP/requirements.txt" || true
    say "The update did not finish. The JazAI you had was not replaced."
  else
    say "The installation did not finish. Fix the problem above and run this again."
  fi
  exit 1
}

step "Copying JazAI to $NEW"
if [ -d "$APP" ]; then
  ask "JazAI is already installed here. Replace the program files? Your data is not touched." || { say "Stopped."; exit 1; }
fi
run mkdir -p "$DATA"
if [ "$DRY" = 1 ]; then say "[dry run] would copy the program files (without .git)"; else
  rm -rf "$NEW"
  mkdir -p "$NEW"
  ( cd "$SOURCE" && tar --exclude=.git --exclude=__pycache__ -cf - . ) | ( cd "$NEW" && tar -xf - ) || { rm -rf "$NEW"; say "Copying failed. Nothing was replaced."; exit 1; }
fi

step "Building JazAI's Python environment (downloads packages from PyPI; this takes a few minutes)"
run "$PY" -m venv "$VENV" || keep_old
run "$VENV/bin/python" -m pip install --disable-pip-version-check -r "$NEW/requirements.txt" || keep_old

step "Checking the installation"
if [ "$DRY" = 1 ]; then say "[dry run] would check that PySide6, requests and aiohttp import"; else
  "$VENV/bin/python" -c 'import PySide6, requests, aiohttp; print("Python packages import: ok")' || keep_old
  "$VENV/bin/python" -m py_compile "$NEW/src/app/ui/chat_app.py" || keep_old
fi
if [ -d "$APP" ]; then
  run rm -rf "$APP.previous"
  run mv "$APP" "$APP.previous"
fi
run mv "$NEW" "$APP"
if [ "$DRY" = 0 ] && command -v ldconfig >/dev/null 2>&1; then
  LIBS="$(ldconfig -p 2>/dev/null || true)"
  case "$LIBS" in
    *libxcb-cursor*) ;;
    *) say "Note: the JazAI window needs a few system libraries. On Debian or Ubuntu:"
       say "  sudo apt install libxcb-cursor0 libegl1 libxkbcommon-x11-0 libdbus-1-3 libgl1" ;;
  esac
fi

step "Adding the launcher"
run mkdir -p "$BIN" "$DESKTOP_DIR"
if [ "$DRY" = 1 ]; then say "[dry run] would write $BIN/jazai and $DESKTOP_DIR/jazai.desktop"; else
  cat > "$BIN/jazai" <<LAUNCH
#!/usr/bin/env bash
exec "$VENV/bin/python" "$APP/src/app/ui/chat_app.py" "\$@"
LAUNCH
  chmod +x "$BIN/jazai"
  cat > "$DESKTOP_DIR/jazai.desktop" <<ENTRY
[Desktop Entry]
Type=Application
Name=JazAI
Comment=A private AI assistant that runs on your own computer
Exec=$BIN/jazai
Terminal=false
Categories=Utility;
ENTRY
  say "Launcher: $BIN/jazai (and JazAI in your applications menu)"
  case ":$PATH:" in *":$BIN:"*) ;; *) say "Note: $BIN is not on your PATH; use the menu entry or the full path." ;; esac
fi

step "Ollama (the program that runs the AI model)"
if command -v ollama >/dev/null 2>&1 || [ -x "/nonexistent" ]; then
  say "Ollama is installed."
else
  say "Ollama was not found. JazAI needs it to run the model."
  if [ "$INSTALL_OLLAMA" = 1 ]; then
    if ask "Run Ollama's official installer (https://ollama.com/install.sh)? It asks for your password."; then
      if [ "$DRY" = 1 ]; then say "[dry run] would run: curl -fsSL https://ollama.com/install.sh | sh"; else curl -fsSL https://ollama.com/install.sh | sh; fi
    fi
  else
    say "Install it from https://ollama.com/download/linux, or run this script again with --install-ollama."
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
say "Start it from your applications menu, or run: jazai"
say "Voice is optional and is not set up by this script (see docs/linux.md)."
