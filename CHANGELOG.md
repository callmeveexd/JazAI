# Changelog

What changed in each JazAI release, newest first. Release files and checksums are on the
[Releases page](https://github.com/callmeveexd/JazAI/releases). Version numbers follow
`0.MINOR.PATCH` while JazAI is an early release.

## [Unreleased]

- One companion firmware for watch and round board, vector face art and JazAI Raz for Raspberry Pi (not yet tried on real hardware).

- **Early Linux and macOS versions.** One small module now holds every difference between systems (data folders, programs, starting and stopping services, opening folders, volume keys, hardware checks). `setup/install-linux.sh` and `setup/install-macos.sh` install JazAI into your own account without administrator rights, and a new test workflow runs the tests on Windows, Linux and macOS. Windows behaves exactly as before. Linux has been tried in a clean test environment and macOS has not been run on a Mac. Speech setup, a bundled Ollama and a signed macOS app are not done. See `docs/linux.md` and `docs/macos.md`.
- **Terms of Use.** Setup (the Windows installer, its Repair and Update window, and the Linux and macOS scripts) now shows `setup/TERMS.txt` and asks you to type AGREE before it installs or updates anything. `--yes` does not accept the terms; `--accept-terms` does. Your agreement is saved on your computer as a version number and a time, nothing else. The terms cover no malicious use, your own responsibility for your computer and actions, a request that developers publish their changes as a fork, and third-party arbitration for disputes.
- **Smoother setup.** A dropped connection while downloading now ends with a plain message instead of a traceback, the Python installer's result is checked, and setup prints where its log is. A setup test that could download a real installer was fixed earlier in 0.1.10.
- **Internet lookups in the app.** Settings has a new Internet lookups section: the on/off switch (off by default), a Stop button, the websites you approved, a per-hour limit and the list of everything fetched. JazAI goes online only when you ask: "look up the moon on wikipedia", "read example.com/page", then "save that to my library" (kept as unverified). The answer is the page's own opening text with its source and date, not something the AI model writes. See `docs/web-research.md`.

- **Safe internet reader (first piece).** JazAI can read one public web page, or ask Wikipedia, and hand back plain text marked unverified with its address and date. Off by default; it asks once per website, only opens public web addresses, never downloads files, keeps no cookies, limits itself to 20 lookups an hour, logs everything, and treats page text as data, never as orders. Not switched on in the app yet. See `docs/web-research.md`.

- **Kiwix server client (first piece).** JazAI can now talk to a Kiwix server (`kiwix-serve`) running on this computer: list its books, search the whole archive and read an article as plain text, marked unverified. It only connects to this computer, stops at fixed size limits, and never downloads anything. Not switched on yet. See `docs/kiwix.md`.

- Home Assistant integration: Assist can talk to JazAI over the companion link (see home-assistant/README.md).

- **Control your home, with your permission.** Tick devices under Settings > Home > What JazAI may control. JazAI asks the first time, and every time for locks, alarms, doors, heating and cooling. See `docs/home.md`.
- **Ask about your home.** Settings > Home connects JazAI to Home Assistant, read only: "is the front door closed", "are any lights on", "home status". Only the devices you tick are mentioned. See `docs/home.md`.
- **Save notes to Obsidian.** "Make a note: ..." or "save that to Obsidian" creates a new file in one folder of your vault (`JazAI` unless you choose another). JazAI asks the first time and never edits or deletes anything in the vault.
- **Read your Obsidian vault.** Knowledge Library > Choose Obsidian Vault. JazAI reads the Markdown notes into the Knowledge Library as unverified source material, split by heading, so it can use your own notes when you ask. Read only: it never changes a note. It skips hidden folders (such as `.obsidian`), folders named JazAI and any folder you choose, checks again every 30 minutes, re-reads only notes that changed, and drops notes you deleted. **Remove Vault Notes** takes every imported note back out. See `docs/obsidian.md`.
## [0.1.13] - 2026-12-28

Fixes found by checking 0.1.12 again. Tested on Linux with Windows behaviour simulated. The companion firmware is the same as in 0.1.12, so boards do not need flashing again.

**Updating from 0.1.11 or older:** if the update does not go through, restart your computer and run `JazAI-Setup-0.1.13.exe` before opening JazAI.

- **A memory service that hangs no longer holds your next message.** It is sent at once, also from a companion device, and closing still waits for the earlier save.
- **A message that could not be saved to memory is now said** in the chat instead of being lost silently.
- **Typed text stays** on the Brain page and in the orb's quick chat while JazAI is still answering.
- **Hold to talk** released before the microphone had opened no longer leaves it listening.
- **Importing the same Kiwix archive again** updates it instead of adding every article twice. Copies added earlier stay. A failed import leaves nothing behind.
- **Updates.** An update or going back that does not work is now explained in the reopened JazAI. This applies to updates made from 0.1.13 onward.
- **JazAI Setup's Repair and Update** no longer change anything while JazAI is open.
- A damaged conversation-saving setting no longer stops JazAI from starting, and one enormous word in a command no longer freezes the window.

## [0.1.12] - 2026-12-28

A stability release: 0.1.10 and 0.1.11 were searched for anything that could crash, freeze or lose data. Almost every fix below is for a problem that was in both. The fixes were tested on Linux with Windows behaviour simulated; the companion firmware was tested in an emulator, not on a real board.

**Updating from 0.1.10 or 0.1.11:** quit Ollama first (its tray icon, or end `ollama.exe` in Task Manager). If JazAI itself had started Ollama, Windows keeps the old program folder in use and the update puts the old version back. Running `JazAI-Setup-0.1.12.exe` with JazAI closed works too and keeps your data. From 0.1.12 on this is no longer needed.

- **Opening and closing.** The window opens at once while Ollama and the memory service start; a message you type early is answered when they are ready. Closing during an answer no longer freezes the window, and closing while the brain map or a model was loading no longer crashes. Starting JazAI twice shows the window that is already open.
- **No more frozen window** while the brain map is drawn, memories are copied, a calendar is read, Kiwix is searched, a ZIM file is imported or services are checked.
- **Your data is safer.** Reminders, calendar links, companion pairings and other settings are no longer replaced by an empty file when their file is busy or damaged; a damaged file is kept next to the new one as `.damaged`. A damaged Knowledge Library or personality file no longer stops JazAI from opening.
- **Memory.** Saving a memory no longer holds back the answer, and a memory service that hangs can no longer hold up a reply or closing for minutes.
- **Voice.** Stop and Hold to talk during speech no longer lock up the voice helper. It works with Windows user names such as José, starts without asking the internet, turns the microphone off after 30 seconds if JazAI has gone, ends together with JazAI, is started again if it crashes, and copes with headsets being plugged in and out.
- **Proxies.** With a proxy server set in Windows, JazAI still reaches its own services on this computer, and voice data never goes through the proxy.
- **Companion link on the PC.** Switching it off or closing JazAI is quick with a device connected, one failed connection can no longer switch the link off unnoticed, very long answers no longer disconnect the device, **Forget all devices** cuts off connected devices at once, and a question asked while JazAI speaks is no longer lost.
- **Companion firmware.** The screen, touch and buttons keep working while JazAI speaks. A PC that went to sleep is noticed within 45 seconds. The screen no longer stays black for seconds after a touch while the PC is off. Long answers over the phone path no longer stall. A board whose display cannot start no longer restarts for ever. To reset a board, hold BOOT when "JazAI" appears after power-on (holding it while plugging in starts the chip's flashing mode instead). A setup page that was opened and forgotten closes after 10 minutes if the board already has a saved network. **Boards need the new firmware for these.**
- **Updates and setup.** An update that fails puts the old version back and reopens it, at every step that was tested. Setup works with names such as Jürgen and O'Brien, Repair no longer breaks JazAI's Python environment and finishes a voice setup that is only partly there, an older installation is upgraded by a newer setup file, and Setup does not replace JazAI while it is open.
- **Calendar.** One odd event no longer hides a whole calendar, and some repeating events that were missing are shown.
- **Python versions are unchanged** (3.14.11 for JazAI, 3.13.17 for voice). They are the newest ones that have a Windows installer and work with every package JazAI needs.

## [0.1.11] - 2026-12-26

- **JazAI on a watch.** The companion firmware now also builds for the Waveshare ESP32-S3-Touch-AMOLED-2.06 watch (410 x 502 screen). Both touch chips that Waveshare ships in it are recognised, the PWR button shows the next screen, and on battery the screen switches off after a minute. The build workflow makes one file for each board. Built and run in an emulator, not yet tested on a real watch.
- **New home screens.** Swipe left or right (or use the settings page) for **Face**, **Clock**, **Status** and **Words**. Clock shows the time, date, battery and Wi-Fi; Status shows Wi-Fi, JazAI, battery and memory card; Words shows what you said and the answer in large letters. A small live face sits on each. The PC sends the device its time, so the clock needs no internet. A 12 or 24 hour clock can be chosen.
- **Micro SD card on the watch.** A card of up to 32 GB (FAT32) is recognised and keeps a small log of events such as "paired" or "cannot reach the PC". It never holds what you say, JazAI's answers, passwords or the pairing code, and the firmware never formats a card.
- **Battery level** is shown on both boards.
- **Fixed: Check access point** always failed for a network whose PC address is found automatically.
- **Fixed: the companion firmware compiles with the touch screen driver.** The build workflow now also fetches SensorLib.
- **Board debugging over USB, and finding JazAI automatically.** The board now answers a small set of commands on its USB cable (status, I2C scan, Wi-Fi scan, access point check, saving a network, restart) for a separate debugging tool (not in this repository yet), and sends a short status line every five seconds. On a Home Wi-Fi the PC address can be left as `auto`: the board asks the local network where JazAI is and JazAI answers (only when the companion link and "Allow devices on my network" are on, and only to computers on the local network), so nobody types an IP address. Pairing still needs the 6-digit code.

- **Companion settings page, port, direct links and a phone hotspot path.** The board gets a small gear icon (and a two-second hold of BOOT, and the spoken phrase "hey jaz open settings") that opens a scrollable settings page: the networks it knows, which one to use (Automatic tries each in turn), the JazAI port, volume, **Check access point** (tries every saved network and ranks them by signal and how fast JazAI answers), and setup from your phone. A board can now save up to four networks: home Wi-Fi, the PC's own Mobile Hotspot (no router needed), a phone hotspot (cellular, reaching the PC through a Tailscale Funnel address over an encrypted, certificate-checked connection), or its own Wi-Fi that the PC joins. In JazAI, Settings > Companion can change the port, shows the addresses a board can use and what Tailscale reports, and turns the phone path on (off by default, separate port, tokens only, locks itself after repeated wrong tokens). See `docs/companion-phone.md`.

- **One living face.** The companion's face now flows from each expression to the next on springs instead of jumping. While it waits it blinks at uneven moments, looks around, winks, whistles, sways and smiles; it leans in while listening, with rings that brighten with your voice; a bead runs around the edge while it thinks; its mouth follows its voice; it gets drowsy and yawns before it sleeps, and is startled when woken. There is also an offline face (when it loses the PC), a ringing bell when a reminder is due, and a happy face when you say thanks.
- **Brightness and battery saver.** The companion's settings page has a brightness from 10% to 100% and a battery saver (Auto, Always or Off). On battery the screen rests sooner and the Wi-Fi and processor slow down while nothing is happening; talking always runs at full speed. The display sleeps while it is dark, and the speaker amplifier is on only while JazAI speaks. Battery life has not been measured on a real board yet.
- **Idle screen.** After 45 seconds of nothing the device shows **Dream** (the face asleep under a night sky, with the time), **Orbit** (a planet goes round once a minute), **Clock**, or **Off**. Choose it on the settings page. Everything drifts slowly to protect the AMOLED.
- **Fixed:** the board's screen never dimmed while connected because the reply to its own ping counted as activity. The faces and idle screens were drawn and checked on a computer but not yet run on a real board.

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
