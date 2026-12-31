# JazAI on Linux (early version)

JazAI also runs on Linux. This is an early version: it has automated tests and has been installed in a clean Linux test environment, but it has not been tried on every distribution or desktop. Please report what does not work.

## Install

1. Download the release `.zip` from the [Releases page](https://github.com/callmeveexd/JazAI/releases), unzip it, and open a terminal in that folder.
2. Run:

```bash
bash setup/install-linux.sh
```

The script asks before it replaces anything, needs no administrator rights, and copies JazAI into your own account. Add `--dry-run` first to see what it would do without changing anything.

First it shows the [Terms of Use](../setup/TERMS.txt) and asks you to type AGREE. Nothing is installed if you decline. (`--accept-terms` answers for you; only use it after reading them.)

What it does:
- Finds Python 3.11 or newer (install `python3` and `python3-venv` if it asks).
- Copies JazAI to `~/.local/share/JazAI/app` and builds its Python environment in `~/.local/share/JazAI/venv`.
- Adds a `jazai` command in `~/.local/bin` and a JazAI entry in your applications menu.
- Offers to download the model (`qwen3.5:2b`, about 2 GB) if Ollama is installed.

Ollama is the program that runs the model. Install it from [ollama.com/download/linux](https://ollama.com/download/linux), or run the script with `--install-ollama` and it will offer to use Ollama's official installer (that one asks for your password).

## Libraries the window needs

The window toolkit needs glibc 2.34 or newer on x86-64 and 2.39 or newer on 64-bit ARM.

On Debian or Ubuntu: `sudo apt install libxcb-cursor0 libegl1 libxkbcommon-x11-0 libdbus-1-3 libgl1`. Other distributions have the same libraries under similar names.

## Where things are

Everything JazAI keeps is in `~/.local/share/JazAI` (or `$XDG_DATA_HOME/JazAI`): `config`, `data` (memory), `logs`, `app` and `venv`.

## What works differently

- **Updates:** the installed copy is built to update itself like the Windows one (**Settings > About > Updates**). The folder swap is covered by tests, but a full update has not been tried end to end yet.
- **Voice commands** ("open the calculator", "volume up"): programs and folders open with your desktop's own tools (`xdg-open`). Volume uses `pactl` or `amixer`; play, pause and skip need `playerctl`. The first run picks a text editor, calculator, drawing program and file manager that are installed.
- **Speech (voice)** is not set up by the installer script yet. It needs a second Python and a lot of downloads, so it is left for a later version. The companion board needs it to talk.
- **Always-on-top sprite:** some Wayland desktops do not allow a window to stay on top. It then behaves like a normal window.
- The model advisor reads your memory and processor; it cannot see AMD or Intel graphics cards on Linux yet, so it suggests models for your CPU unless it finds an NVIDIA card.

## Uninstall

```bash
bash setup/install-linux.sh --uninstall
```

This removes the program and launcher and keeps your memories, settings and models. Add `--remove-data` to delete those too (it asks you to type DELETE).
