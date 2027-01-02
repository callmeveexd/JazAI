# Privacy

JazAI runs on your computer. There are no accounts, no analytics and no crash reports, and it does not send your chats, memories, voice, calendar or files anywhere.

## What stays on your computer

- Chats, memories (Hindsight), the Knowledge Library, reminders, settings and your calendar copies live in `%LOCALAPPDATA%\JazAI`.
- The AI model runs in Ollama on your PC. Voice (hearing and speaking) runs on your PC; no audio leaves it.
- With the Observation Lock on, new chat messages are not saved. While it is off, JazAI also notes how you like answers, your words for things and your corrections in `config/learned.json` on this computer; type "what have you learned about me" to see it and "forget what you learned about me" to clear it. Copying memories from another brain only happens when you pick them and confirm.
- Text from the model, a web page or a calendar event is only shown or read out. It can never start a command, reminder or website teardown; those are recognised by plain rules in what you type or say.

## Everything JazAI can contact

| What | When | Where | What is sent |
| --- | --- | --- | --- |
| Update check | When JazAI starts, at most once a day | `api.github.com` (this project's latest release) | A plain request; nothing about you |
| Update download | Only when you click **Update now** | `github.com/callmeveexd/JazAI/releases/download/` | A plain request; the file is checked against its published SHA-256 |
| Setup, Repair and update downloads | Only for parts that are missing | `python.org`, `github.com`, `pypi.org` (Python packages), the Ollama model registry and, for voice, `huggingface.co` (the hearing model) | Plain download requests. Python, Ollama and the speaking files are checked against a pinned SHA-256, JazAI itself against the checksum published with its release; packages and models are checked by the tools that fetch them |
| Changing the AI model | Only when you choose another model and confirm | The Ollama model registry | A plain download request |
| Website teardown | Only when you ask, after you say yes for that site | The one site you name | A plain request for one page |
| Internet lookups | Only if you turn them on in Settings, and then only when you ask JazAI to look something up; each site except English Wikipedia needs your Yes first | The page you asked for | A plain request for one page, or your search words for Wikipedia; no cookies, no login |
| Home Assistant | Only if you connect it in Settings > Internet Access > Home | The Home Assistant address you typed | Your access token, requests for device states, and the changes you allow |
| Kiwix catalog search | Only when you click its button or say "find a zim for ..." | The public Kiwix catalog | Your search text |
| `.zim` download | Only when you press **Download** and say yes | `download.kiwix.org` and the mirror it sends you to | A plain request for that file and its checksum |
| Local Kiwix server | Only if you start one | `127.0.0.1` (this computer) | Your search text; it never leaves this computer |
| Calendar link | Every 30 minutes and on **Sync now**, only if you added a link | The link you added (public https addresses only) | A plain request; the link is kept private and never logged |
| Companion device | Only if you turn it on | Your own network (default: this computer only), or the internet through Tailscale if you also turn on the [phone hotspot path](companion-phone.md) | Sound and text between your PC and your device |

Nothing else is contacted. If you use an Ollama, Hindsight or Kiwix that is already on your computer, JazAI talks to it on `127.0.0.1` and leaves it as it is.

## Uninstalling

Run the setup file with the action `uninstall` (for example `JazAI-Setup-X.Y.Z.exe uninstall`, or `.\JazAI-Setup.ps1 uninstall`). It removes JazAI's program files (with its own copy of Ollama) and shortcuts and keeps your settings, memory and Knowledge Library unless you add `--remove-data`. See [setup/README.md](../setup/README.md).

## Questions

Open an issue at <https://github.com/callmeveexd/JazAI/issues>.
