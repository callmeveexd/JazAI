# JazAI on macOS (early version, untested on a Mac)

JazAI is prepared for macOS 12 and newer, on Apple Silicon and Intel Macs. **The maintainer does not own a Mac, so this has never been run on one.** The automated tests run on a macOS machine on GitHub for every change, and the installer script is checked there, but nobody has opened the finished app on a real Mac yet. Please report what does not work.

## Install

1. You need Python 3.10 or newer (the Python that comes with Apple's command line tools is too old). Install it from [python.org](https://www.python.org/downloads/macos/) or with Homebrew: `brew install python`.
2. Install Ollama from [ollama.com/download/mac](https://ollama.com/download/mac) (or `brew install ollama`) and open it once.
3. Download the release `.zip` from the [Releases page](https://github.com/callmeveexd/JazAI/releases), unzip it, open Terminal in that folder, and run:

```bash
bash setup/install-macos.sh
```

Add `--dry-run` first to see what it would do without changing anything. It needs no administrator rights.

First it shows the [Terms of Use](../setup/TERMS.txt) and asks you to type AGREE. Nothing is installed if you decline. (`--accept-terms` answers for you; only use it after reading them.)

What it does:
- Copies JazAI to `~/Library/Application Support/JazAI/app` and builds its Python environment in `~/Library/Application Support/JazAI/venv`.
- Makes `JazAI.app` in the `Applications` folder inside your home folder.
- Offers to download the model (`qwen3.5:2b`, about 2 GB).

## About the warning

`JazAI.app` is made on your own Mac by the script, so macOS does not block it. It is not signed or notarized, so it cannot be double-clicked from a download, which is why you run the script instead.

## What works differently

- **Updates:** the installed copy is built to update itself (**Settings > Updates**). The folder swap is covered by tests, but a full update has not been tried end to end yet.
- **Voice commands:** programs open with `open -a` (TextEdit, Calculator, Preview and Finder are the starting list), folders with `open`. Volume is changed through AppleScript. Play, pause and skip control the Music app only.
- **Speech (voice)** is not set up by the installer script yet. The companion board needs it to talk.
- Apple Silicon graphics use shared memory; the model advisor counts your total memory and does not yet treat the graphics chip separately.

## Uninstall

```bash
bash setup/install-macos.sh --uninstall
```

This removes the program and `JazAI.app` and keeps your memories, settings and models. Add `--remove-data` to delete those too (it asks you to type DELETE).
