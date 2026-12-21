# JazAI

A private AI assistant that runs on your own Windows PC. It chats using a local model, remembers things only when you allow it, and can search an offline knowledge library.

> **Status:** early public release. Everything under **Available now** works from source today. Everything under **Planned** is on the roadmap and is **not built yet**.

## Available now

- **Local chat** with the `qwen3.5:2b` model through [Ollama](https://ollama.com). Nothing is sent to a cloud AI service.
- **Long-term memory** through Hindsight, with a separate private memory bank for each installation.
- **Observation Lock** (on by default): your messages are not saved to memory until you unlock it.
- **Knowledge Library**: search offline knowledge, search the Kiwix catalog, and import `.zim` archives. See [docs/knowledge-library.md](docs/knowledge-library.md).
- **Model advisor**: checks your computer's memory, graphics card and disk, recommends a `qwen3.5` model that fits, and lets you switch models from Settings. JazAI asks before downloading anything. See [docs/model-advisor.md](docs/model-advisor.md).
- **Setup program (early version)**: installs the app, its Python environment and the model, with Repair, Update, Backup, Restore, Diagnostics and Uninstall. Every download is checked against a pinned checksum. Tested on one computer so far. See [setup/README.md](setup/README.md).
- **Desktop app** with five pages: Chat, Brain Viewer, System Monitor, Settings and Knowledge Library.

## Quick start

You need Windows 10 or later, [Python 3.14](https://www.python.org/downloads/), [Git](https://git-scm.com/downloads) and [Ollama](https://ollama.com/download).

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
| Chat | Talk to JazAI. The lock button turns conversation saving on or off. |
| Brain Viewer | Shows the optional Brain Dashboard if you run it. |
| System Monitor | Shows whether Ollama, Hindsight and the dashboard are online. |
| Settings | Shows the current model, memory and service settings. |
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

## Run the tests

```powershell
$env:PYTHONPATH = "src"
py -m unittest discover -s tests
```

## Planned

These are goals, in rough order. None of them is finished yet.

- [ ] **One installer (.exe).** A single Windows installer so the commands above are no longer needed. An early version that runs from PowerShell is in [setup/](setup/); the single .exe is not built yet.
- [ ] **Voice.** Speak to JazAI and hear it answer, using speech recognition and speech output that run locally.
- [ ] **Voice and text commands.** JazAI can run actions on your computer when you ask. Planned safeguards: only actions from an approved list, a confirmation prompt before anything that changes or deletes data, and a log of everything it ran.
- [ ] **ESP32 companion.** A small round ESP32 board with a screen, microphone and speaker, showing an animated JazAI mascot. The board connects over Wi-Fi to JazAI running on your PC. The PC does the listening, thinking and speaking, and the board is the face. The first target is a round ESP32-S3 board such as the Waveshare ESP32-S3 Touch AMOLED 1.75".

## License

JazAI is released under the [MIT License](LICENSE).

The optional `.zim` import helper (`src/app/core/zim_helper.py`) uses `libzim`, which is licensed GPL-3.0-or-later. It runs as a separate process and is not required to use JazAI. See [src/app/core/ZIM_HELPER_LICENSE.txt](src/app/core/ZIM_HELPER_LICENSE.txt).
