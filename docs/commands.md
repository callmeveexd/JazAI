# Commands

You can type or say simple commands and JazAI does them directly, without asking the AI model.

| Say | What happens |
| --- | --- |
| `open notepad`, `open downloads`, `go to youtube` | Opens an app, folder or website **from your list** |
| `what time is it`, `what's the date` | Tells you |
| `set a timer for 5 minutes` | Timer (up to 24 hours); JazAI tells you when it ends |
| `volume up`, `volume down`, `mute` | Changes the volume |
| `pause`, `play`, `next song`, `previous song` | Media keys |

## Your list

Settings > Folder Access > Commands > **Edit my apps, folders and sites** opens `commands.json`:

```json
{
    "apps": { "notepad": "notepad.exe", "code": "C:\\Users\\you\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe" },
    "folders": { "jazai": "%LOCALAPPDATA%\\JazAI" },
    "sites": { "youtube": "https://youtube.com" }
}
```

Only names on this list can be opened. Website entries must start with `http://` or `https://`.

## Safety

- Commands are recognised by plain rules, not by the AI model, so nothing the model writes or a web page says can run one.
- The first time you use an action JazAI asks you to confirm. After you choose Yes it remembers that action and runs it without asking. **Forget saved approvals** in Settings clears this.
- Telling the time, the date and timers never ask.
- Every command is logged to `%LOCALAPPDATA%\JazAI\logs\commands.log`.
- Spoken commands work through Hold to talk like typed ones.
