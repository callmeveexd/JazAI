# JazAI Setup

One program to install, repair, update, check, back up, restore and uninstall JazAI.

```powershell
.\JazAI-Setup.ps1                 # menu
.\JazAI-Setup.ps1 install         # install everything
.\JazAI-Setup.ps1 diagnostics
```

Add `-DryRun` to any action to see what it would do without changing anything.

## What it installs

Python 3.14.11, Ollama 0.40.24, the JazAI app (from GitHub), JazAI's own Python environment, the AI model your computer suits (it asks first), a Desktop shortcut, and optionally Node.js for the Brain Dashboard.

It never replaces an Ollama, Hindsight or memory database that is already on your computer.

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
py -m unittest test_jazai_setup test_gui
```
