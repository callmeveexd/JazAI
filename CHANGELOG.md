# Changelog

What changed in each JazAI release, newest first. Release files and checksums are on the
[Releases page](https://github.com/callmeveexd/JazAI/releases). Version numbers follow
`0.MINOR.PATCH` while JazAI is an early release.

## [Unreleased]

- **Voice setup works on newer PCs.** The speech files are now downloaded using the certificate checking built into Windows. Before, a missing root certificate stopped the download with `CERTIFICATE_VERIFY_FAILED` and left JazAI silent.
- **Faster replies.** JazAI asks the model to answer directly instead of writing long hidden reasoning first, which could take minutes on a computer without a graphics card.
- **Clearer messages.** If the model takes too long, JazAI says so and suggests a smaller one. If the speech files are missing, the talk button and Settings > Voice say so and point to Repair.

## [0.1.10] - 2026-12-22

- **Setup no longer stops if the voice download fails.** A dropped connection or timeout while fetching the extra Python for the optional voice step now just skips voice (Repair can retry) instead of ending the whole install before the desktop shortcut and final checks.
- **Safer setup tests.** A setup test could download and run a real Python installer when the computer was online. It is now fully mocked, and a new test covers a dropped connection.
- Tidied unused imports in the tests.
- **A clearer memory bank.** JazAI now tells its memory what is worth keeping (lasting facts, not small talk or secrets), adds four standing rules, labels each memory with the device (and the person and room when set), and stores each message as a dated line. Older memories are not changed, a mission you wrote yourself is kept, and it costs no extra processing. See `docs/memory-profile.md`.
- **Companion board firmware.** Firmware for the Waveshare ESP32-S3-Touch-AMOLED-1.75C: set up Wi-Fi from your phone, pair with the 6-digit code, press BOOT to talk, and the round screen shows idle, listening, thinking and speaking faces. A GitHub workflow builds the flashable file. First version, not yet tested on real hardware.
- **Choose JazAI's voice.** Settings > Voice has a list of 28 stock English voices (British and American, women and men) with a Hear it button. Emma stays the default. The companion device uses the same voice.
- **Copy memories between brains.** On the Brain page, pick memories from another brain and copy them into this one after a confirmation. The other brain is never changed and duplicates are skipped.
- **Calendar.** Ask "what's on my calendar today?" or "what's my next meeting?". JazAI reads a calendar file (`.ics`) and answers with plain rules; event text is only read out, never run as a command. Read-only.
- **Calendar sync.** Add your Google, Outlook or Apple calendar with its private calendar link (Settings > Calendar). Links refresh every 30 minutes, are hidden while typed, never written to logs, and only fetched from public https addresses. Several calendars can be merged.
- **Automated installer build and code-signing preparation.** A GitHub Actions workflow builds the setup exe from the repository, the exe carries a product name and version, and the README has a code signing policy. Free signing from the SignPath Foundation has been applied for; until it is approved the installer is unsigned.
- **A rewritten README** grouped into Install, What it does, Pages, Privacy, Planned and For developers, plus this changelog and a privacy page.

## [0.1.9] - 2026-12-21

- **One setup file that carries everything.** `JazAI-Setup-X.Y.Z.exe` now contains Python, a CPU-only Ollama and the app itself, so installing downloads very little.
- **Small Ollama.** JazAI builds its own Ollama package for the CPU (about 33 MB instead of about 2 GB) by dropping the NVIDIA, AMD and Vulkan graphics libraries from the official download. An Ollama you already have is never touched.
- **Offline pack.** `py tools\build_offline_pack.py` gathers the Python packages and the AI model into a `JazAI-Offline-Pack` folder; put it beside the setup exe and install with no internet for those parts.
- **Python 3.13 installer pinned** for the voice helper, with its checksum.
- **Quick chat from the orb.** Click the pop-out orb to open a small chat panel next to it: type or hold Talk and read the reply, even while the main window is minimized.

## [0.1.8] - 2026-12-21

- **Reminders.** "remind me to call mom in 20 minutes", "what are my reminders", "cancel reminder 2". Understood by plain rules, kept on your computer, shown and spoken when due.
- **Website teardown.** Ask "how is example.com built?" and JazAI asks before reading a site for the first time, reads only that one page and lists the technologies it can see, and refuses addresses that are not on the public internet.
- **Status ring** on the Chat page (online, listening, thinking, speaking, offline, and the model in use) and the **JazAI orb**, an original animated character you can show on the Chat page or pop out onto your desktop.
- **Brain page: explore.** Search memories, filter by kind, read a memory in full, trace the path between two memories, see the most linked memories, and minimize each panel. The 3D points move more smoothly.
- **Tidy-up.** Memory titles stop at the first " | ", and unused code was removed.

## [0.1.7] - 2026-12-21

- **Companion link.** A small Wi-Fi device can use JazAI as its brain: the device shows a 6-digit code to pair, then sends microphone sound and plays the speech it receives. Off by default and listens on this computer only unless you allow your network. A simulator on your PC stands in for real hardware. No board firmware yet.
- README updated for voice, commands, updates, personality and the 3D Brain map.

## [0.1.6] - 2026-12-21

- **Brain map in 3D.** Rotate, zoom and pan, with depth shading and an auto-rotate option.
- The map settles its layout before it is shown (no jitter), draws smaller and faster points, and stops drawing while hidden.
- **Fix:** the Brain page failed to load because background tasks were not given a progress callback.

## [0.1.5] - 2026-12-21

- **Brain window.** A page that draws Hindsight's memory graph with the chat laid over it. Tick other brains to view them together with the one JazAI uses (view only).
- Setup defaults to the `qwen3.5:2b` model.

## [0.1.4] - 2026-12-21

- **Assistant name and speaking style** (Settings > Personality): a name and wake word, what to call you, and a tone. Memory, honesty and what the assistant may do do not change.
- **Installer:** pinned to a release, an optional voice step, and a one-file `.exe` build.

## [0.1.3] - 2026-12-21

- The Settings page scrolls, so every control is reachable on small screens.

## [0.1.2] - 2026-12-21

- **Fix:** the self-update helper no longer locks the folder it renames, so the program folder swap completes.

## [0.1.1] - 2026-12-21

The first tagged release. It includes everything built since the first public version on 2026-12-19:

- **Chat with a local model** through Ollama (default `qwen3.5:2b`), with long-term memory in Hindsight that is recorded only when Observation Lock allows it.
- **Knowledge Library:** local retrieval from documents and Kiwix archives you choose to import, kept separate from personal memory and marked unverified.
- **Model advisor:** looks at your computer, suggests which `qwen3.5` model it can run, and switches only when you ask.
- **Hindsight and the Brain dashboard** start and stop with JazAI.
- **Push-to-talk voice:** hear and speak, all on your computer.
- **Safe local commands**, typed or spoken, run directly without asking the model.
- **Self-update** from tagged GitHub releases, checked against the published SHA-256, with a way back to the previous version.
- **Setup program** (early version) to install, repair, check, back up and restore JazAI.
