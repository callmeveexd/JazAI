# Changelog

What changed in each JazAI release, newest first. Release files and checksums are on the
[Releases page](https://github.com/callmeveexd/JazAI/releases). Version numbers follow
`0.MINOR.PATCH` while JazAI is an early release.

## [Unreleased]

### Added

- "practice from wiki": JazAI asks its model questions made from wiki articles you already have, checks the answers against the article, and keeps what it missed to help with a closely matching question later. Also tools/practice_wiki.py. The model is not retrained. Not yet tried with a real model, a real .zim archive or on Windows.

## [0.2.9] - 2027-01-02

Tested with automated tests on Linux, not yet on Windows, a real Raspberry Pi or a real board.

### Added

- Matching examples of how people ask things are shown to the AI model. You can import your own in Settings.
- With conversation saving on, JazAI learns your answer preferences and corrections. Ask "what have you learned about me" to see or clear them.
- "practice from wiki" quizzes the AI model from wiki articles you already have.
- Follow-ups are understood: "and 20% of that?", "make it 10 minutes", "again", and an answer to a question JazAI just asked.
- The AI model gets a short note about what a message is asking for, such as several questions, a wanted length, or a wrong last answer.
- tools/reasoning_check.py has --comprehension and --no-think.
- **JazAI Imager**, a Windows program that makes a ready Raz memory card from the official Raspberry Pi OS, already paired with JazAI on your PC, and that writes and sets up companion boards. You choose a purpose for each device and can switch every part on or off ([imager/README.md](imager/README.md)).
- **JazAI Raz works for your PC**: sub tasks go to a paired Raz, and this PC takes over if Raz drops out. Switch it off in Settings > Internet Access > Companion.
- **Raz finds your PC by itself** over Wi-Fi, a router, a cable straight into the PC, or USB-C, and finds it again when its address changes. It checks that it is really your PC before it sends its key.
- **Raz shares memory**: what you tell it while the PC is off goes into the PC's memory later, if conversation saving is on there.
- Each Raz has its own choices, on its web page or with `jazai-raz use`.

### Changed

- Model replies lose greetings, filler, closing offers and raw math code. Text you ask JazAI to write is left alone.

## [0.2.8] - 2027-01-01

### Changed

- The AI model gets much shorter instructions and is told to answer directly, without greetings, repeated rules or invented menus.
- Asking JazAI to send, call, buy, pay, book, print, change files or install now gets an instant "I can't" instead of made-up steps.
- Fewer ordinary sentences are mistaken for commands, and timers with spelled-out numbers work.
- "Think harder" is now off unless you switch it on. On a computer without a graphics card it did not finish in time, so hard questions only took about two minutes longer.

### Fixed

- The check for whether the chosen model is installed used the wrong Ollama address, so tools/reasoning_check.py reported that Ollama was not running.

## [0.2.7] - 2027-01-01

### Added

- Harder questions (puzzles, comparisons, "why", step by step) let the AI model think before it answers. Switch it off with "Think harder" in Settings > About > Model.
- More everyday math is worked out without the AI model, and a clearly wrong sum in a model reply gets a correction note.
- Task lists understand more ordering words, can use the result of the step before, and end with a summary of what was done.
- Common typos and casual phrasing ("im looking for...") are understood.
- tools/reasoning_check.py measures the model's reasoning on your own computer.

### Fixed

- A Kiwix download that loses its connection carries on from where it stopped instead of starting over.
- A task list no longer stops while a download runs. The next task starts, and the list waits only when a task has to read the files.
- JazAI states its installed version instead of a made-up one, also for "the version you are on".
- "continue" while a list is running says where the list is.
- Tasks starting with "lastly", and the typo "tel be", are understood.

## [0.2.6] - 2027-01-01

Tested with automated tests on Linux, not yet on Windows.

- **Fixed:** a task list with its own lead-in, such as "we are going to test some tasks: ...", went to the AI model instead of running.
- The AI model has one tool, a Kiwix search: when you ask for a wiki in words the built-in commands miss, JazAI searches the catalog and asks before downloading anything. The model cannot download.
- **Fixed in task lists:** items of a shopping list stay together, notes and reminders keep their words, "stop all tasks" works, and a writing task gets the result of the task before it.
- **Fixed in wiki requests:** "french cooking" is a topic and no longer filters by language, "download wikipedia offline" searches the catalog, and with searches switched off it no longer says it is searching.
- **Fixed in everyday requests:** misspelled "tomorrow" in reminders, questions about timers no longer start one, "show me an example" is ordinary chat, and more ways of asking the time, date and help are answered at once.
- **Fixed in Settings:** a setting that cannot be saved now says so.
- "grab me the first aid english kiwix" searches the Kiwix catalog, and "search survival guides" searches your own .zim files and library.

## [0.2.5] - 2026-12-31

Tested with automated tests on Linux, not yet on Windows.

- **Several tasks in one message** are listed and done in order: the next starts when the one before has finished, including a search, download or question box. Actions use JazAI's own tools, writing and explaining go to the AI model one at a time. "stop tasks" ends the list. A task it cannot do is reported, not invented.
- "Run through what you can do and can't do" shows the real list, including what JazAI cannot do.
- The AI model stays loaded for 30 minutes after a reply, so a follow-up does not wait for it to load again. It keeps using memory during that time.

## [0.2.4] - 2026-12-31

Tested with automated tests on Linux, not yet on Windows.

- **Settings > About > What's new** shows the changelog.
- **Fixed:** "what did the update do", "show me the changelog" and similar are answered from the changelog. Before, the AI model could make up an answer.

## [0.2.3] - 2026-12-30

Tested with automated tests on Linux, not yet on Windows.

- **Common requests answered at once, without the AI model:** sums, percentages, tips and bill splitting, unit conversions, shopping and to-do lists, date questions, coins and dice.
- **Fixed in sub tasks:** long results are shown whole instead of being cut; a request with no task no longer starts one; progress lines no longer replace what "save that" saves; a companion device is told the answer appears on the computer.
- **Fixed:** runs of spaces inside a line are kept, so copied code is not altered.
- **Kiwix from chat:** "use kiwix to grab survival wikis" now searches the real catalog and lists numbered results; "download 1-3" asks once, then downloads them one after another. JazAI no longer leaves that to the AI model.
- **Save a Wikipedia article from chat:** "save wiki first aid" reads it and keeps it in the Knowledge Library (needs internet lookups turned on).
- **"What have you learned"** lists your .zim archives and saved articles. With conversation saving on, JazAI also remembers each addition.
- Everyday words no longer pull unrelated saved articles into answers.
- **Less mixing of old requests:** the model is told to ignore remembered requests you did not ask about. This may not stop it every time.
- **More wordings understood:** alarms ("wake me in 10 minutes"), countdowns, volume, digits of pi and e, "what version are you", "what's new", "what can you do", "look up survival wiki".
- **Fixed:** shopping-list requests are no longer taken as reminders, calendar or website requests; "the day after tomorrow" gives the right day; "every day" no longer sets a one-off reminder.
- **Fixed:** ordinary chat no longer starts a Kiwix search, a Wikipedia save or sub tasks by accident.
- Greetings and thanks are no longer saved to or searched in memory.
- **Settings in five tabs:** Voice / Persona, Internet Access, Wiki, Folder Access and About. System Monitor moved into About, and the Obsidian buttons into Folder Access.
- **New:** switches for Kiwix search, downloads and saving articles (Wiki tab), and adding or removing the folders JazAI can open (Folder Access tab).
- **The Desktop and Start menu shortcuts use JazAI's icon** (`app-icon.png`). On an existing install, run JazAI Setup > Repair once after updating.
- When JazAI explains how to use a command, it writes it as: like for example "find zim for first aid".
- **Questions about JazAI** ("how do I change your voice") get fixed, checked answers, and the model is now told what the app can and cannot do.

## [0.2.2] - 2026-12-30

- **Fixed:** catalog results had no Download button, because Kiwix's links are on `lb.download.kiwix.org`.
- **"Grab ifixit english zim"** (also "get", "download", "fetch") searches the catalog, picks the closest match in that language and asks to download it. It is saved where JazAI searches it.
- "How do I solder / disassemble / unclog ..." questions also search your `.zim` files.
- **Sub tasks.** "Sub agent: ..." or "break this down: ..." splits a job into up to four steps, works on each with the local model and combines them. It writes text and code; it does not run anything. "Stop tasks" ends it.
- **`.help tools`** lists the actions JazAI understands, with a wording for each.

## [0.2.1] - 2026-12-30

Tested with automated tests on Linux. The new page and downloads have not been run on Windows, and the download has not been tried against the real Kiwix servers.

- **Answers from your .zim files.** "Pull up a guide how to ...", "put together a survival fire guide" and, when you have .zim files, practical "how do I start / build / fix ..." questions are answered with the article's own text and the file it came from.
- **Download a .zim after you say yes.** "Find a zim for ..." searches the Kiwix catalog. A download starts only from the Download button, shows the size first, can be cancelled and is checked against Kiwix's SHA-256.
- **Browser page.** Read a web page or a .zim article as plain text and save it to your Knowledge Library.
- **The web Brain Dashboard is gone**, with its Node.js install step. The built-in Brain page is unchanged.
- **Fixed:** the text in the Brains panel on the Brain page is no longer cut off.
- **Optional extras as checkboxes.** Setup asks once which extras to add: voice and `.zim` file import. It runs the needed commands on your computer. **JazAI Setup > Extras** adds more later. No `.zim` file is downloaded.

## [0.2.0] - 2026-12-31

New features, and fixes found while testing them. The new work was tested with automated tests on Linux, with Windows behaviour simulated and stand-ins for outside services. The companion firmware and JazAI Raz have not been tried on real hardware, and the Linux and macOS versions are early.

**Updating from 0.1.x:** use **Settings > Updates > Update now**, or run `JazAI-Setup-0.2.0.exe` once it is on the release page. JazAI now has [Terms of Use](https://github.com/callmeveexd/JazAI/blob/main/setup/TERMS.txt). Setup asks you to agree to them. After updating from 0.1.x with **Update now**, JazAI asks the first time it starts.

### Your home, notes and the internet

All of these do nothing until you set them up or turn them on.

- **Ask about your home.** Settings > Home connects JazAI to Home Assistant: "is the front door closed", "are any lights on", "home status". Only the devices you tick are mentioned. See `docs/home.md`.
- **Control your home, with your permission.** Tick devices under Settings > Home > What JazAI may control. JazAI asks the first time, and every time for locks, alarms, doors, heating and cooling.
- **Talk to JazAI from Home Assistant.** A new integration lets Assist send questions to JazAI over the companion link. See `home-assistant/README.md`.
- **Read your Obsidian vault.** Knowledge Library > Choose Obsidian Vault reads your Markdown notes in as unverified source material. It never changes a note. See `docs/obsidian.md`.
- **Save notes to Obsidian.** "Make a note: ..." creates a new file in one folder of your vault. JazAI asks the first time and never edits or deletes anything there.
- **Internet lookups.** Off by default. "Look up the moon on wikipedia" or "read example.com/page", then "save that to my library". JazAI asks before opening a website you have not allowed (English Wikipedia is built in) and logs what it fetched. The answer is the page's own text with its address and date, marked unverified. It has not yet been checked against the real internet. See `docs/web-research.md`.
- **Kiwix server client.** The part that talks to a local `kiwix-serve` is included, but nothing in the app uses it yet, and it has not been tried with a real server. See `docs/kiwix.md`.

### Looks and wording

- **Your own avatar.** Settings > Avatar: use your own picture or make a face. See `docs/avatar.md`.
- **Pop out / Pop in** button for the orb.
- **Your own wording and app icon.** `src/app/branding` holds a text file and the icon. An update replaces that folder, so keep a copy of your changes.

### Devices and other systems

- **One companion firmware file** for both the round board and the watch. It finds out which board it is on. This detection has not been tried on a real board. Boards that run the 0.1.12 firmware keep working and do not need flashing. See `firmware/JazAI_Companion/README.md`.
- **JazAI Raz (new, never run on a real Raspberry Pi).** A Raspberry Pi can be a home base that uses the PC when it is on and a small model when it is off. See `raz/README.md`.
- **Early Linux and macOS versions.** `setup/install-linux.sh` and `setup/install-macos.sh` install JazAI into your own account. Linux has been tried in a clean test environment; macOS has not been run on a Mac. Speech setup, a bundled Ollama and a signed macOS app are not done. See `docs/linux.md` and `docs/macos.md`.
- **Vector face drawings** (`art/`) and their compiler are in the source for future screen sizes. The two boards do not use them yet.

### Setup

- Setup (the Windows installer, its Repair and Update window, and the Linux and macOS scripts) shows the Terms of Use and asks you to type AGREE before it installs or updates. `--yes` does not accept them; `--accept-terms` does. Your agreement is saved on your computer as a version number and a time.
- If Repair or Update fails partway, the previous app is put back. Update no longer replaces a newer version with an older one. Uninstall and Restore ask you to close JazAI first.
- A dropped connection while downloading now ends with a plain message, the Python installer's result is checked, and setup prints where its log is.

### Fixes

- Website teardown and calendar links connect to the same address that was checked, so a site cannot point JazAI at your own network in between.
- "Cancel the timer" no longer starts another one, and spoken times such as "half an hour" or "two and a half minutes" work.
- "Cancel my 5 pm reminder" no longer takes the 5 for a reminder number.
- A message sent while Observation Lock is on stays unsaved, even if you unlock before the answer arrives.
- A website teardown asked from a companion device now sends it the result, not only "Looking".
- With Observation Lock on, `commands.log` keeps the kind of action, the outcome and the time, not your words. Entries already in the log are not changed.
- Calendar events with Windows time zone names, and repeating events across summer time, show the right time.
- Approval boxes say when a request came from a companion device.
- Talking or using the orb's quick chat no longer erases a half-typed message.
- Knowledge Library text such as "x < 5" is no longer cut out as if it were a web tag.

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
