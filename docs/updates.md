# Updates

The installed copy of JazAI can update itself from this project's GitHub releases.

## For you

- On start (at most once a day) JazAI looks for a newer release. If there is one, a banner appears at the top of the Chat page with **Update now** and **What's new**.
- **Settings > About > Updates** shows the version, has **Check for updates**, **Update now**, and **Go back to the previous version**.
- Updating downloads the release, checks it against the SHA-256 checksum published with it, closes JazAI, swaps the program folder and reopens JazAI. This takes from a few seconds to a few minutes, and no window is open meanwhile. Your memory, settings, models and voice are not touched. If installing the new packages fails, the old version comes back automatically.
- The previous version is kept as `app.previous`, so you can roll back.
- If an update or going back does not work, the reopened JazAI says so in the chat.
- If JazAI reopens on the old version, Windows would not let go of the program folder. The usual cause is an Ollama that JazAI 0.1.11 or older started: end `ollama.exe` in Task Manager (or restart the computer) and update again, or run the newest `JazAI-Setup-X.Y.Z.exe` with JazAI closed. It upgrades the installed copy and keeps your data.
- **JazAI Setup** in the Start menu can update too. Close JazAI first (Repair and Update refuse while it is open).
- Progress and errors are written to `%LOCALAPPDATA%\JazAI\logs\update.log`.
- A git or development folder never updates itself; only the installed copy does.
- **Update now** shows the new version's [Terms of Use](../setup/TERMS.txt) before installing it, if you have not already agreed to that terms version. Declining leaves your install as it was. Setup asks you to type AGREE when you install or update through it.

## Safety

- Only release files from `github.com/callmeveexd/JazAI/releases/download/` are downloaded. Anything else is refused.
- A download that does not match its published checksum is deleted and nothing changes.
- The check sends nothing about you: it is a plain request for the latest release.
- Nothing changes while JazAI is running; the swap happens after it closes.

## Publishing a release (maintainers)

1. Change `VERSION` (for example `0.2.0`), add a `## [0.2.0]` section to `CHANGELOG.md` and commit both.
2. Run `py tools/make_release.py`. It builds `JazAI-0.2.0.zip` and `JazAI-0.2.0.zip.sha256` in `../JazAI-Releases`.
3. Create a GitHub release tagged `v0.2.0` and attach both files. Mention in the notes if a feature needs a setup rerun (for example `voice\setup_voice.ps1`): an update does not touch the voice environment.
4. Pin and build the installer: see [code-signing.md](code-signing.md). Do not run `make_release.py` for this version again: the new zip would not match the published one.
