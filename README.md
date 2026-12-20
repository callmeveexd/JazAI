# JazAI

**A local-first AI desktop assistant for Windows, powered by Python, Ollama, Qwen, and Hindsight memory.**

JazAI is an open-source project focused on bringing local AI conversation and long-term memory together in a desktop application.

The goal is to give users a locally operated assistant with control over conversation storage and memory.

---

## Overview

JazAI combines three main components:

| Component | Purpose |
|---|---|
| Python | Application logic and desktop interface |
| Ollama | Runs the local language model |
| Hindsight | Provides long-term memory |

The default language model is `qwen3.5:2b`.

## Features

- **Local AI:** Connects to Ollama running on the user's computer.
- **Desktop interface:** Built with PySide6.
- **Long-term memory:** Uses Hindsight to retain and retrieve information.
- **Installation-specific memory:** Generates a separate memory bank ID for each installation.
- **Observation Lock:** Conversation saving is disabled by default.
- **Conversation history:** Keeps the most recent 20 message objects in the active conversation.
- **Service monitoring:** Checks local Ollama and Hindsight availability.
- **Optional Brain Viewer:** Supports an optional local dashboard.

## Privacy and Memory Controls

JazAI is designed to give users control over whether new conversation messages are retained.

**Observation Lock is enabled by default.**

When locked:
- New conversation messages are not saved to long-term memory.
- Existing memory can still be retrieved.
- Conversation history remains available during the active session.

When conversation saving is enabled:
- User messages can be retained by Hindsight.
- Memory is stored through the local Hindsight service.

Runtime configuration and memory data are stored under:

`%LOCALAPPDATA%\JazAI`

JazAI communicates with its local services through localhost. The language model runs through the user's local Ollama installation.

## Requirements

- Windows 10 or later.
- Python 3.14.
- Ollama.
- Qwen model `qwen3.5:2b`.

Python dependencies are pinned in `requirements.txt`.

## Installation

### 1. Install Python

Install Python 3.14 and ensure Python is available from PowerShell.

### 2. Install Ollama

Download Ollama:

https://ollama.com/

Open PowerShell and download the model:

```powershell
ollama pull qwen3.5:2b
```

### 3. Download JazAI

Clone or download this repository from GitHub.

If downloading the ZIP file, extract it to a folder on your computer.

### 4. Open the project folder

Open PowerShell in the main JazAI project folder, where `requirements.txt` is located.

In File Explorer, open the folder, click the address bar, type `powershell`, and press Enter.

### 5. Install dependencies

Run:

```powershell
python -m pip install --upgrade pip
python -m pip install -r .\requirements.txt
```

### 6. Launch JazAI

From the project folder, run:

```powershell
python .\src\app\ui\chat_app.py
```

JazAI checks for its local services and attempts to start Ollama and Hindsight when they are not already running.

## Running Tests

From the project folder:

```powershell
python -m unittest discover -s tests -v
```

The current tests use mocks for engine safeguards and do not require a live Ollama or Hindsight session.

## Project Structure

```text
JazAI/
├── LICENSE
├── README.md
├── requirements.txt
├── src/
│   └── app/
│       ├── core/
│       │   └── engine.py
│       └── ui/
│           └── chat_app.py
└── tests/
    └── test_engine.py
```

## Project Status

This is the public source release of JazAI.

A standalone Windows installer is not included in this release.

Features and installation procedures may change as development continues.

## Roadmap

Planned areas for future development:

- Improve installation and setup automation.
- Expand automated testing.
- Improve memory management and user controls.
- Expand desktop interface functionality.
- Improve packaging for Windows distribution.

## License

JazAI is distributed under the MIT License.

See the [LICENSE](LICENSE) file for license terms.