# Privacy

JazAI runs on your computer. There are no accounts, no analytics and no crash reports, and it does not send your chats, memories, voice, calendar or files anywhere.

## What stays on your computer

- Chats, memories (Hindsight), the Knowledge Library, reminders, settings and your calendar copies live in `%LOCALAPPDATA%\JazAI`.
- The AI model runs in Ollama on your PC. Voice (hearing and speaking) runs on your PC; no audio leaves it.
- With the Observation Lock on, new chat messages are not saved. Copying memories from another brain only happens when you pick them and confirm.
- Text from the model, a web page or a calendar event is only shown or read out. It can never start a command, reminder or website teardown; those are recognised by plain rules in what you type or say.

## Everything JazAI can contact

| What | When | Where | What is sent |
| --- | --- | --- | --- |
| Update check | When JazAI starts, at most once a day | `api.github.com` (this project's latest release) | A plain request; nothing about you |
| Update download | Only when you click **Update now** | `github.com/callmeveexd/JazAI/releases/download/` | A plain request; the file is checked against its published SHA-256 |
| Installer downloads | Only for parts the setup file does not already carry | `python.org`, `github.com`, the Ollama model registry, and the voice helper's model sources | Plain download requests; every file is checked against a pinned SHA-256 |
| Website teardown | Only when you ask, after you say yes for that site | The one site you name | A plain request for one page |
| Kiwix catalog search | Only when you click its button | The public Kiwix catalog | Your search text |
| Calendar link | Every 30 minutes and on **Sync now**, only if you added a link | The link you added (public https addresses only) | A plain request; the link is kept private and never logged |
| Companion device | Only if you turn it on | Your own network (default: this computer only) | Sound and text between your PC and your device |

Nothing else is contacted. If you use an Ollama, Hindsight or Kiwix that is already on your computer, JazAI talks to it on `127.0.0.1` and leaves it as it is.

## Uninstalling

Run the setup file with the action `uninstall` (for example `JazAI-Setup-X.Y.Z.exe uninstall`, or `.\JazAI-Setup.ps1 uninstall`). It removes JazAI's program files and shortcut and keeps your settings, memory and Knowledge Library unless you add `--remove-data`. See [setup/README.md](../setup/README.md).

## Questions

Open an issue at <https://github.com/callmeveexd/JazAI/issues>.
