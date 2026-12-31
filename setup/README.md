# JazAI Setup

One program to install, repair, update, check, back up, restore and uninstall JazAI.

```powershell
.\JazAI-Setup.ps1                 # menu
.\JazAI-Setup.ps1 install         # install everything
.\JazAI-Setup.ps1 diagnostics
```

Add `-DryRun` to any action to see what it would do without changing anything.

## What it installs

Python 3.14.11, Ollama 0.40.24, the JazAI app (a pinned, checksum-verified GitHub release), JazAI's own Python environment, the AI model (`qwen3.5:2b`, or the one you already chose in JazAI; it asks before downloading it), optional voice (a second Python 3.13 environment, speech packages and models, about 1 GB; skip with `-NoVoice`), a Desktop shortcut, and optionally Node.js for the Brain Dashboard.

If voice cannot be set up, the install still finishes and Repair can try again.

It never replaces an Ollama, Hindsight or memory database that is already on your computer.

If Update (or an upgrade) cannot finish, because packages do not install or the new version does not start, the version you had is put back. Close JazAI before Restore and Uninstall too.

If an older JazAI is installed, `install` upgrades it to the version this setup brings and keeps your settings and data. The version before is kept, so **Settings > Updates > Go back to the previous version** still works. Close JazAI before you install, update or repair.

## One file

`JazAI-Setup-X.Y.Z.exe` (attached to each release) is this same program in a single file: double-click it to install, or run it with an action, for example `JazAI-Setup-0.1.3.exe diagnostics`. It is not code-signed, so Windows SmartScreen may warn the first time (More info > Run anyway). Compare its SHA-256 with the `.sha256` file next to it on the release page.

Maintainers: after publishing a release run `py tools\pin_release.py X.Y.Z`, commit the lock file, then `powershell -ExecutionPolicy Bypass -File tools\build_installer.ps1`. All release steps: [docs/code-signing.md](../docs/code-signing.md).

## After installing

Installing adds **JazAI Setup** to the Start menu: a window with Diagnostics, Repair, Update, Backup and Restore. Uninstall is run from PowerShell (`.\JazAI-Setup.ps1 uninstall`), because a program cannot remove the folder it is running from.

## Safety

- Python, Ollama, Node.js and the JazAI app are checked against a pinned SHA-256 in `components.lock.json` and refused if they differ. **Update** checks a newer JazAI against the checksum published with its release.
- Python packages and models are fetched by pip, Ollama and the speech library, which do their own checks.
- A download with no pinned checksum is refused.
- Uninstall removes only JazAI's program files (with its own copy of Ollama) and shortcuts. Your settings, Knowledge Library and memory are kept.

## Offline use

Point `-OfflineDir` at a folder containing the installer files named in `components.lock.json`. They are still checked against the pinned checksums.

## Tests

```powershell
py -m unittest test_jazai_setup test_gui test_installer_stub test_setup_defaults
```
