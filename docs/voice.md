# Voice

JazAI can listen when you hold a button and can read its replies out loud. All of it runs on your computer.

- **Hearing:** faster-whisper (`base.en`), CPU.
- **Speaking:** Kokoro-82M through kokoro-onnx, voice `bf_emma` (a calm British voice).

## Set it up

Run once from the JazAI folder in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File voice\setup_voice.ps1
```

Add `-InstallPython` if you have no Python 3.12 or 3.13 (it installs 3.13 with winget). It builds a separate environment in `%LOCALAPPDATA%\JazAI\voice` and downloads about 500 MB of speech models. The speaking files are checked against pinned checksums; the hearing model comes from Hugging Face through the speech library. JazAI itself keeps using its own Python.

If the download stops with `CERTIFICATE_VERIFY_FAILED`, update JazAI and run the setup again. If the talk button says "Voice files missing", choose Repair in JazAI Setup.

## Use it

- **Hold to talk** (Chat page): hold the button, speak, let go. The words are typed into the chat and sent.
- **Speak replies out loud** (Settings → Voice): off by default. **Stop voice** silences it at any time.
- Without the setup, JazAI works exactly as before and the button says "Voice not set up".

## Choose a voice

**Settings > Voice / Persona > Voice > Speaking voice** lists 28 stock English voices: 8 British and 20 American, women and men. **Emma** (British, woman) is the default. Pick one and press **Hear it** to preview it. The choice is saved, applies to spoken replies straight away, and is used by the companion device too.

All of them are the stock Kokoro voices that come with the speech model, so nothing new is downloaded. The list shows English voices only because hearing is set to English. JazAI does not copy or imitate any real person's voice.

## Privacy and safety

- The microphone is open only while you hold the button (30 seconds at most). Nothing is saved to disk.
- The helper listens only on `127.0.0.1:3910` and requires a secret token stored in `%LOCALAPPDATA%\JazAI\config\voice.token`. Requests from web pages or with a wrong host name are refused.
- No always-on listening and no wake word yet; that is a bigger privacy decision and is left for later.

## Licenses

Kokoro code MIT, Kokoro model weights Apache-2.0, faster-whisper MIT, Whisper models MIT. JazAI does not copy or imitate any real person's voice.
