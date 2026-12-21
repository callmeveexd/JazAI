# JazAI Setup

One program to install, repair, update, check, back up, restore and uninstall JazAI.

```powershell
.\JazAI-Setup.ps1                 # menu
.\JazAI-Setup.ps1 install         # install everything
.\JazAI-Setup.ps1 diagnostics
```

Add `-DryRun` to any action to see what it would do without changing anything.

## What it installs

Python 3.14.11, Ollama 0.40.24, the JazAI app (a pinned, checksum-verified GitHub release), JazAI's own Python environment, the AI model your computer suits (it asks first), optional voice (a second Python 3.13 environment, speech packages and models, about 1 GB; skip with `-NoVoice`), a Desktop shortcut, and optionally Node.js for the Brain Dashboard.

If voice cannot be set up, the install still finishes and Repair can try again.

It never replaces an Ollama, Hindsight or memory database that is already on your computer.

## One file

`JazAI-Setup-X.Y.Z.exe` (attached to each release) is this same program in a single file: double-click it to install, or run it with an action, for example `JazAI-Setup-0.1.3.exe diagnostics`. It is not code-signed, so Windows SmartScreen may warn the first time (More info > Run anyway). Compare its SHA-256 with the `.sha256` file next to it on the release page.

Maintainers: after publishing a release run `py tools\pin_release.py X.Y.Z`, commit the lock file, then `powershell -File tools\build_installer.ps1`.

## After installing

Installing adds **JazAI Setup** to the Start menu: a window with Diagnostics, Repair, Update, Backup and Restore. Uninstall is run from PowerShell (`.\JazAI-Setup.ps1 uninstall`), because a program cannot remove the folder it is running from.

## Safety

- Every download is checked against a pinned SHA-256 in `components.lock.json` and refused if it differs.
- A download with no pinned checksum is refused.
- Uninstall removes only JazAI's program files and shortcut. Your settings, Knowledge Library and memory are kept.

## Offline use

Point `-OfflineDir` at a folder containing the installer files named in `components.lock.json`. They are still checked against the pinned checksums.

## Tests

```powershell
py -m unittest test_jazai_setup test_gui test_installer_stub
```
