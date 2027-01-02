# JazAI

A private AI assistant that runs entirely on your own computer (Windows first; early Linux and macOS versions are included, see below). It chats with a local model, remembers things only when you allow it, can listen and speak, and keeps a 3D map of what it remembers.

> **Status:** early public release (version 0.2.x), tested mostly on one computer. Everything under **What it does** is built; where something has not been tried for real, it says so. Everything under **Planned** is not built yet.

## Install

Download `JazAI-Setup-X.Y.Z.exe` from the [Releases page](https://github.com/callmeveexd/JazAI/releases) and run it. It installs JazAI, its Python environment, a small CPU-only copy of Ollama (unless you already have Ollama) and the AI model, then adds a Desktop shortcut.

- The exe already contains Python, Ollama and the app, so it downloads very little. Put a `JazAI-Offline-Pack` folder next to it and the Python packages and the AI model are installed from there too, with no downloads except the optional voice models. See [docs/offline-pack.md](docs/offline-pack.md) and [docs/ollama-bundle.md](docs/ollama-bundle.md).
- The installer is not code-signed yet, so Windows SmartScreen may warn the first time (**More info > Run anyway**). Compare its SHA-256 with the `.sha256` file next to it on the release page.
- Python, Ollama and JazAI itself are checked against a pinned checksum. See [setup/README.md](setup/README.md) for Repair, Update, Backup, Restore, Diagnostics and Uninstall.
- JazAI updates itself: it tells you when a new release exists and installs it when you click **Update now**. See [docs/updates.md](docs/updates.md).
- **Linux and macOS (early):** unzip a release and run `bash setup/install-linux.sh` or `bash setup/install-macos.sh`. See [docs/linux.md](docs/linux.md) and [docs/macos.md](docs/macos.md). They are less tested than Windows: the Linux one has only been tried in a clean test environment, and the macOS one has never been run on a Mac.
- By installing or updating JazAI you agree to the [Terms of Use](setup/TERMS.txt): no malicious use, you are responsible for your own computer and actions, and disputes go to a third-party arbitrator. The installers show them and ask you to type AGREE first.

<details>
<summary>Run from source instead</summary>

You need Windows 10 or later, [Python 3.14](https://www.python.org/downloads/), [Git](https://git-scm.com/downloads) and [Ollama](https://ollama.com/download).

```powershell
git clone https://github.com/callmeveexd/JazAI.git
cd JazAI
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
ollama pull qwen3.5:2b
py src\app\ui\chat_app.py
```

JazAI starts Ollama and Hindsight for you if they are not running. The first start can take a minute.
</details>

## What it does

**Talk and remember**
- **Local chat** with `qwen3.5:2b` through [Ollama](https://ollama.com). Nothing goes to a cloud AI service. A model advisor checks your memory, graphics card and disk and suggests a bigger model if yours can run it ([docs/model-advisor.md](docs/model-advisor.md)).
- **Long-term memory** (Hindsight), a separate private bank per installation. The **Observation Lock** is on by default: nothing you say is saved until you unlock it.
- **Knowledge Library**: search offline knowledge, import `.zim` archives, or download one after you say yes. Ask for a guide and JazAI shows the article with its source.
- **Browser**: read a web page or `.zim` article as plain text. Imported text is always marked unverified ([docs/knowledge-library.md](docs/knowledge-library.md)).
- **Obsidian notes**: point JazAI at your vault and it reads your Markdown notes into the Knowledge Library, read only and marked unverified. It skips hidden folders and any folder you name, re-reads only what changed, and never changes a note ([docs/obsidian.md](docs/obsidian.md)). Say "make a note: ..." and it creates a new file in one folder of your vault, after asking the first time.
- **Voice** (optional): hold a button to talk and hear replies. Speech recognition and speech output run on your PC ([docs/voice.md](docs/voice.md)).
- **Personality**: pick the assistant's name (also its wake word), what it calls you, and a speaking style ([docs/personality.md](docs/personality.md)).

- **Internet lookups** (off by default): "look up the moon on wikipedia" or "read example.com/page". The answer is the page's own text, marked unverified; not yet checked against the real internet ([docs/web-research.md](docs/web-research.md)).

**See what it is doing**
- **Status ring and orb**: online, listening, thinking or speaking, and which model is in use. Swap the ring for an animated orb ([docs/hud.md](docs/hud.md)).
- **Pop-out orb with quick chat**: the orb can live on your desktop as its own always-on-top window. Click it to open a small chat panel next to it, type or hold **Talk**, and read the reply, even when the main window is minimized. Double-click opens the main window ([docs/sprite.md](docs/sprite.md)).
- **Your own avatar**: use your own picture or make a face ([docs/avatar.md](docs/avatar.md)).
- **Brain map**: a 3D map of what JazAI remembers. Drag to rotate, search, filter, read a memory in full, and shift-click two memories to trace the path between them. Tick other brains to view them together, and copy chosen memories into this brain with a button that asks first ([docs/brain.md](docs/brain.md), [docs/brain-explore.md](docs/brain-explore.md)).

**Get things done**
- **Instant answers** without the AI model: sums, percentages, tips, unit conversions, shopping and to-do lists, date questions, coins and dice, and common questions about JazAI. Type `.help tools` for examples.
- **Sub tasks**: "sub agent: ..." splits a job into a few steps and works through them; it only produces text.
- **Safe commands** (typed or spoken): open apps, folders and websites from a list you control, time and date, timers, volume and media keys. Each new action asks first and everything is logged ([docs/commands.md](docs/commands.md)).
- **Reminders**: "remind me to call Sam tomorrow at 3". Alerts are shown and spoken; ask for your list or cancel one by voice or text ([docs/reminders.md](docs/reminders.md)).
- **Calendar**: add your Google, Outlook or Apple calendar with its private calendar link (or an exported `.ics` file), then ask "what's on my calendar today?" or "what's my next meeting?". Online calendars refresh every 30 minutes; it is read-only and needs no sign-in ([docs/calendar.md](docs/calendar.md)).
- **Website teardown**: "how is example.com built?" reads one public page (never runs its scripts) and reports the framework, hosting, tracking and more. It asks before each new site ([docs/teardown.md](docs/teardown.md)).

- **Home Assistant**: ask how things are at home, and let JazAI change only the devices you allow. It asks every time for locks, alarms, doors, heating and cooling ([docs/home.md](docs/home.md)).

**Connect a device**
- **Companion link (PC side)**: a small Wi-Fi device can use JazAI as its brain. Off by default, pairs with a 6-digit code the device shows, and a simulator on your PC stands in for real hardware. Firmware for two Waveshare boards, the round ESP32-S3-Touch-AMOLED-1.75C and the ESP32-S3-Touch-AMOLED-2.06 watch, is included as a first version (one file for both boards), not yet tested on real hardware ([firmware](firmware/JazAI_Companion/README.md), [docs/companion.md](docs/companion.md)).
- **Talk to JazAI from Home Assistant**: Assist can send questions to JazAI over the companion link ([home-assistant/README.md](home-assistant/README.md)).
- **JazAI Raz**: a Raspberry Pi that pairs with your PC, takes sub tasks from it and answers while it is off. Never run on a real Pi yet ([raz/README.md](raz/README.md)).
- **JazAI Imager**: makes Raz memory cards and sets up companion boards, each with its own purpose. Not tried with a real card or board yet ([imager/README.md](imager/README.md)).

## Pages

| Page | What it does |
| --- | --- |
| Chat | Talk to JazAI. The lock button turns conversation saving on or off. |
| Brain | The 3D memory map with the chat laid over it. |
| Settings | Five tabs: Voice / Persona, Internet Access, Wiki, Folder Access, and About (updates, model, whether Ollama and Hindsight are running). |
| Knowledge Library | Search offline knowledge, search the Kiwix catalog, download or import a `.zim` file. |
| Browser | Read a web page or a `.zim` article as plain text. |

## Privacy

- The model and the memory service run on your computer.
- With the Observation Lock on, new messages are not saved. Existing memory can still be used to answer.
- On its own, JazAI contacts GitHub (to see if a new release exists; nothing about you is sent) and nothing else. The Kiwix catalog is searched only when you click its button, and a website teardown reads only the site you name, after you say yes. A `.zim` file is downloaded only when you press Download and say yes. A calendar link you add is read every 30 minutes. If you set them up, JazAI also talks to your Home Assistant, and fetches a web page or Wikipedia article when you ask it to look something up. Everything JazAI can contact is listed in [docs/privacy.md](docs/privacy.md).
- Voice runs on your PC. Setup downloads the speech models once; after that no audio leaves it.
- Replies from the model can never trigger commands, reminders or teardowns: those are recognized by plain rules in what you type or say.

## Code signing policy

Free code signing for the Windows installer is provided by [SignPath.io](https://signpath.io), with a certificate from the [SignPath Foundation](https://signpath.org). **Status: applied for, not yet approved. Until it is approved the installer is unsigned.**

- The installer is built automatically on GitHub's servers from this repository ([workflow](.github/workflows/build-installer.yml)), and a release is signed only after the maintainer approves the signing request.
- Roles: author, reviewer and approver are all [callmeveexd](https://github.com/callmeveexd), the project's only maintainer.
- Privacy: JazAI sends no personal data anywhere. See [docs/privacy.md](docs/privacy.md) for everything it can contact.
- More: [docs/code-signing.md](docs/code-signing.md).

## Planned

None of these is finished.

- [ ] **Test the companion firmware on real hardware** (both boards).
- [ ] **Finish Linux and macOS.** Early versions are included (an install script for each, the right folders and commands for each system, and automated tests). Still open: trying them on real desktops, speech (voice) setup, a bundled Ollama, and a signed macOS app.
- [ ] **Code-signed installer**, so Windows SmartScreen stops warning. Free signing has been applied for (see Code signing policy).

## For developers

```powershell
$env:PYTHONPATH = "src"
py -m unittest discover -s tests
```

Release steps are in [setup/README.md](setup/README.md); what changed in each release is in [CHANGELOG.md](CHANGELOG.md); how the installer is built and signed is in [docs/code-signing.md](docs/code-signing.md). Notes on the Knowledge Library's optional `.zim` helper: `py -m pip install -r requirements-knowledge-library.txt`; its database is stored in `%LOCALAPPDATA%\JazAI\data\knowledge`, outside this repository.

## License

JazAI is released under the [MIT License](LICENSE). The bundled Ollama is MIT licensed too; its licence ships inside the package.

The optional `.zim` import helper (`src/app/core/zim_helper.py`) uses `libzim`, which is licensed GPL-3.0-or-later. It runs as a separate process and is not required to use JazAI. See [src/app/core/ZIM_HELPER_LICENSE.txt](src/app/core/ZIM_HELPER_LICENSE.txt).

## Notice

JazAI is designed, directed, tested and published by callmeveexd, who decides what it does and reviews every change before it is pushed. It is built with the help of Claude, Anthropic's AI assistant, used as a coding assistant: for debugging and integrating Ollama and Hindsight with JazAI.
