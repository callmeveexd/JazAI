# JazAI

A private AI assistant that runs on your own Windows PC. It chats using a local model, remembers things only when you allow it, and can search an offline knowledge library.

> **Status:** early public release. Everything under **Available now** works today. Everything under **Planned** is on the roadmap and is **not built yet**.

## Available now

- **Local chat** with the `qwen3.5:2b` model through [Ollama](https://ollama.com). Nothing is sent to a cloud AI service.
- **Long-term memory** through Hindsight, with a separate private memory bank for each installation.
- **Observation Lock** (on by default): your messages are not saved to memory until you unlock it.
- **Knowledge Library**: search offline knowledge, search the Kiwix catalog, and import `.zim` archives. See [docs/knowledge-library.md](docs/knowledge-library.md).
- **Model advisor**: checks your computer's memory, graphics card and disk, recommends a `qwen3.5` model that fits, and lets you switch models from Settings. JazAI asks before downloading anything. See [docs/model-advisor.md](docs/model-advisor.md).
- **Setup program (early version)**: installs the app, its Python environment and the model, with Repair, Update, Backup, Restore, Diagnostics and Uninstall. Every download is checked against a pinned checksum. Tested on one computer so far. See [setup/README.md](setup/README.md).
- **Brain map**: a 3D map of what JazAI remembers, drawn from the local memory service, with the chat laid over it. Drag to rotate. It opens the brain in use, and other brains can be ticked to view them together (view only, nothing is changed). Search it, filter it, read a memory in full, and shift-click two memories to trace the path between them. See [docs/brain.md](docs/brain.md) and [docs/brain-explore.md](docs/brain-explore.md).
- **Status ring and orb**: the Chat page shows whether JazAI is online, listening, thinking or speaking, and which model it is using. Switch the ring for an animated orb, or pop the orb out as its own always-on-top desktop window that captions each reply. See [docs/hud.md](docs/hud.md) and [docs/sprite.md](docs/sprite.md).
- **Companion link (PC side)**: a small device can connect over Wi-Fi and use JazAI as its brain. It is off by default, stays on your computer unless you allow your network, and pairs with a 6-digit code the device shows. A simulator on your PC stands in for a real board. No board firmware exists yet. See [docs/companion.md](docs/companion.md).
- **Voice** (optional): push-to-talk and spoken replies. Speech recognition and speech output run on your computer. See [docs/voice.md](docs/voice.md).
- **Safe commands** (typed or spoken): open apps, folders and websites from a list you control, time and date, timers, volume and media keys. The first use of each action asks you, and everything it runs is logged. See [docs/commands.md](docs/commands.md).
- **Personality**: choose the assistant's name (it also works as a wake word for commands), what it calls you, and a speaking style. See [docs/personality.md](docs/personality.md).
- **Self-update**: JazAI tells you when a new release is on GitHub and updates itself when you click **Update now**. Downloads are checksum-verified and you can go back to the previous version. See [docs/updates.md](docs/updates.md).
- **One-file installer**: `JazAI-Setup-X.Y.Z.exe` on the [Releases page](https://github.com/callmeveexd/JazAI/releases). It is not code-signed yet, so Windows SmartScreen may warn on first run. The default model is `qwen3.5:2b`; larger ones can be chosen in Settings.
- **Desktop app** with five pages: Chat, Brain, System Monitor, Settings and Knowledge Library.

## Quick start

The easiest way is the installer: download `JazAI-Setup-X.Y.Z.exe` from the [Releases page](https://github.com/callmeveexd/JazAI/releases) and run it.

To run from source instead, you need Windows 10 or later, [Python 3.14](https://www.python.org/downloads/), [Git](https://git-scm.com/downloads) and [Ollama](https://ollama.com/download).

Open PowerShell and run:

```powershell
git clone https://github.com/callmeveexd/JazAI.git
cd JazAI
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
ollama pull qwen3.5:2b
py src\app\ui\chat_app.py
```

JazAI starts Ollama and Hindsight for you if they are not already running. The first start can take a minute.

To start it again later:

```powershell
cd JazAI
.\.venv\Scripts\Activate.ps1
py src\app\ui\chat_app.py
```

## Using JazAI

| Page | What it does |
| --- | --- |
| Chat | Talk to JazAI. The ring (or orb) shows what it is doing. The lock button turns conversation saving on or off. |
| Brain | A 3D map of JazAI's memories with the chat over it. Search, filter, inspect and trace paths. Tick other brains to view them together. |
| System Monitor | Shows whether Ollama and Hindsight are online. |
| Settings | Model, voice, commands, personality, companion and updates. |
| Knowledge Library | Search offline knowledge, search the Kiwix catalog, import a `.zim` file. |

## Knowledge Library

The Knowledge Library is a local search database. JazAI adds the most relevant passages to the model's prompt when you ask a question. It does not retrain the model, and it is kept separate from your personal memory.

- **Searching the Kiwix catalog** only looks up archive information. Your search phrase is sent to Kiwix over HTTPS. Nothing is downloaded.
- **Importing a `.zim` file** reads an archive you choose from your own computer. To enable this, install the optional helper:

  ```powershell
  py -m pip install -r requirements-knowledge-library.txt
  ```

- **Everything imported is marked `unverified`.** Appearing in an archive does not make a statement true. Each archive's original license and attribution are kept with it.
- The database is stored at `%LOCALAPPDATA%\JazAI\data\knowledge`, outside this repository.

## Privacy

- The model and the memory service run on your computer.
- With the Observation Lock on, new messages are not saved. Memory that already exists can still be used to answer.
- The only network request the Knowledge Library makes on its own is the Kiwix catalog search, and only when you click the button.
- JazAI checks GitHub for a new release when it starts (nothing about you is sent) and downloads one only when you click **Update now**.
- Voice runs on your computer. Setup downloads the speech models once; after that no audio leaves your PC.

## Run the tests

```powershell
$env:PYTHONPATH = "src"
py -m unittest discover -s tests
```

## Planned

These are goals, in rough order. None of them is finished yet.

- [ ] **ESP32 companion firmware.** The PC side and a simulator are done (see above). Still to do: firmware for a round ESP32 board with a screen, microphone and speaker, so a real device shows the orb and talks through JazAI. The first target is a round ESP32-S3 board such as the Waveshare ESP32-S3 Touch AMOLED 1.75".
- [ ] **Reminders and calendar.** "Remind me to..." with spoken alerts, then reading your calendar (only with your permission).
- [ ] **Website teardown.** Ask JazAI how a public web page is built and get a short write-up.
- [ ] **Code-signed installer.** So Windows SmartScreen stops warning on the installer.
- [ ] **Copy memories between brains.** Today other brains can only be viewed together; copying would be a separate step that asks first.

## License

JazAI is released under the [MIT License](LICENSE).

The optional `.zim` import helper (`src/app/core/zim_helper.py`) uses `libzim`, which is licensed GPL-3.0-or-later. It runs as a separate process and is not required to use JazAI. See [src/app/core/ZIM_HELPER_LICENSE.txt](src/app/core/ZIM_HELPER_LICENSE.txt).
