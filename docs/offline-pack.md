# Installing JazAI with almost no downloads

`JazAI-Setup-X.Y.Z.exe` carries these inside itself (about 130 MB in all):
Python 3.14, Python 3.13 (for voice), a trimmed CPU-only Ollama, and the JazAI app. Each is checked against the SHA-256 pinned in
`setup/components.lock.json` before use; if a file is not carried, setup downloads it as before.

The Python packages and the AI model are too big for the exe, so they live in an **offline pack**: a folder named `JazAI-Offline-Pack`.
Put it next to the setup exe (or pass `--offline-dir FOLDER`) and setup uses it automatically:

- `wheels` and `voice-wheels`: every Python package JazAI needs, installed with pip's `--no-index`. The pack's `MANIFEST.json` lists a SHA-256 for each; if one is wrong, the whole pack is refused.
- `models`: the AI model in Ollama's own layout. Files over 1.8 GB are stored as `.partNN` pieces and joined (and checksum-checked) when copied into Ollama's model folder.

Still downloaded: the voice models (about 0.8 GB, optional).

## Building (maintainer)

```powershell
ollama pull qwen3.5:2b                  # once, so the model is on this PC
py tools\build_offline_pack.py          # Python installers, wheels, model, manifest -> ..\JazAI-Releases\JazAI-Offline-Pack
powershell -File tools\build_installer.ps1
```

The pack is a few GB, over GitHub's 2 GB per-file limit, so it is meant to be copied (USB drive, network share, cloud folder) rather than attached to a release.
