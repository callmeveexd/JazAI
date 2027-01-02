# Companion link

A companion is a small device that is JazAI's face: a round screen, a microphone and a speaker. It talks to JazAI
running on your PC over Wi-Fi. **The PC does the listening, thinking and speaking**; the device only sends microphone
sound and plays the sound and face states it receives. Nothing leaves your network, unless you turn on the optional
[phone hotspot path](companion-phone.md).

JazAI includes a **simulator** (a round animated face in a window) so you can try everything without hardware.

## Turn it on and pair

1. **Settings > Internet Access > Companion**, tick **Turn on the companion link**. It is off by default and listens on this computer only.
   For a real board, also tick **Allow devices on my network**.
2. Start pairing on the device. **The device shows a 6-digit code on its own screen.**
3. Type that code into **Settings > Internet Access > Companion** and press **Pair**. (You can type it first too; it is remembered for
   5 minutes.) JazAI tells you which device paired, and the device gets a secret token it keeps for next time.
4. To try it without hardware, click **Open simulator**. It shows its code the same way a board does.

Windows may ask whether to allow JazAI through the firewall the first time you allow network devices; allow it on private networks only.

At most 3 devices can wait to pair at once, and a waiting device gives up after 5 minutes. **Forget all paired
devices** removes every pairing (devices then show a new code).

Voice must be set up for hearing and speaking (see [voice.md](voice.md)). Without it the companion still works by text.
Companion requests appear in the Chat page and use the same memory, personality and safe commands as typed ones.

## Protocol (version 1)

Connect a WebSocket to `ws://<PC address>:3920/ws`. Web pages are refused (any request with an `Origin` header).
Text messages are JSON objects with a `type`; sound is sent as binary messages.

**Device to PC**

| Message | Meaning |
| --- | --- |
| `{"type":"hello","code":"123456","device":"name"}` | First message (within 10 s). To pair, send the 6-digit `code` the device is showing (make up a new random one for each pairing attempt); once paired, send `token` instead. |
| `{"type":"listen_start"}` | Start of a spoken request. Interrupts any speech. |
| binary frames | Microphone sound: 16 kHz, 16-bit signed little-endian, mono, up to 30 s total. |
| `{"type":"listen_end"}` | End of the request; JazAI transcribes and answers. |
| `{"type":"say","text":"..."}` | A typed request (up to 1000 characters). |
| `{"type":"stop"}` | Stop speaking. |
| `{"type":"ping"}` | Answered with `{"type":"pong","now":...,"utc_offset":...}`: the PC's time (seconds since 1970, UTC) and how many seconds local time is ahead of UTC, for the device's clock. |

**PC to device**

| Message | Meaning |
| --- | --- |
| `{"type":"pairing","state":"waiting"}` | The code was accepted as a request; show it and wait for the user to type it into JazAI. |
| `{"type":"welcome","name":"Friday","protocol":1,"token":"..."}` | Accepted. It also carries `now` and `utc_offset` (see `ping`). `token` is sent only when pairing; store it and send it in `hello` from then on. |
| `{"type":"state","value":"idle"}` | Face state: `idle`, `listening`, `thinking`, `speaking`. |
| `{"type":"alert","text":"..."}` | A reminder is due: ring a bell and show the text (at most 80 characters). The user puts it away with the button; the device also drops it after about 30 seconds. |
| `{"type":"happy"}` | The person said thanks: smile for a couple of seconds. |
| `{"type":"transcript","text":"..."}` | What JazAI heard (empty text means it did not catch anything). |
| `{"type":"reply","text":"..."}` | The written answer, for captions. A very long answer is cut so that the message fits a board's 9000 byte buffer. |
| `{"type":"speak_start","rate":24000}` | Speech sound follows. |
| binary frames | Speech sound: 16-bit signed little-endian mono at `rate`, in pieces of up to 8192 bytes. |
| `{"type":"speak_end"}` | Speech finished. |
| `{"type":"error","message":"..."}` | Something went wrong; the message is safe to show. |

## A Raz as a companion

[JazAI Raz](../raz/README.md) uses the same link and the same pairing. Its first message also carries `"role":"raz"`, its `name` and what it `uses` (`jobs`, `home`, `memory`); the connection then stays open for the messages described in `src/app/core/helper_link.py`: `job`, `job_done`, `job_failed`, `memories`, `memories_kept` and `memories_held`. A job is text for Raz's own model and its answer is text for you: neither is ever run as a command.

Before `hello`, a device may send `{"type":"prove","nonce":"..."}`. JazAI answers `{"type":"proof","macs":[...]}`, one HMAC-SHA256 for each paired device over the nonce and JazAI's own address, keyed with the hash of that device's token. A Raz uses this to recognise its PC at a new address before it sends the token.

## Home screens

The firmware has four home screens, **Face**, **Clock**, **Status** and **Words**, for the round Waveshare 1.75C board and the 2.06 watch. Swipe to change. They are drawn on the device from messages it already gets, plus the PC's time. Details: [the firmware README](../firmware/JazAI_Companion/README.md).

After 45 seconds of nothing the device shows its **idle screen**: **Dream** (the face sleeps under a night sky with the time), **Orbit**, **Clock** or **Off**. Choose it on the device's settings page. The device does this by itself; the PC sends nothing for it.

The settings page also has **Brightness** and a **Battery saver** (Auto, Always or Off). On battery the screen rests sooner, and the Wi-Fi and processor slow down while nothing is happening; talking always runs at full speed.

## Settings page on the device

Touch the small gear at the bottom of the face (or hold BOOT for two seconds, or say **"hey jaz open settings"**; say "hey jaz close settings" or "hey jaz go back" to leave) and the board shows a scrollable page: which network it is using, **Automatic** or a fixed network, the JazAI **port**, **volume**, **Check access point**, and **Edit networks on phone**. Two messages are involved:

| Message | Meaning |
| --- | --- |
| `{"type":"ui","action":"settings"}` | PC to device: open the settings page. |
| `{"type":"ui","action":"close"}` | PC to device: close it. |

The PC recognises the spoken phrase itself with fixed rules (`src/app/core/companion_ui.py`); the AI model never sees it and the device only receives the words `settings` or `close`. The phrase needs the PC link; without it, use the gear or BOOT.

The port can be changed in JazAI (Settings > Internet Access > Companion) and on the board (Settings page, or the setup page). Both must agree. More about networks, direct links and the phone path: [companion-phone.md](companion-phone.md).

## Finding JazAI on the network, and the USB console

**Discovery.** A Home Wi-Fi network on the board can have the PC address `auto`. The board then broadcasts `JAZAI-DISCOVER 1` (UDP port 3922) on the local network and JazAI answers `JAZAI-HERE 1 <port>` to the sender, whose address is the PC. JazAI answers only when the companion link is on and *Allow devices on my network* is ticked, only to local-network addresses, at most 20 answers per 10 seconds, and the answer contains nothing but the port. Finding JazAI is not pairing: the board still shows its 6-digit code and you type it into JazAI.

**USB console.** Over the USB cable (and only there) the board accepts one JSON object per line, for example `{"cmd":"status","id":1}`, and answers `@{"id":1,"ok":true,...}`. It also raises events by itself (`@{"ev":"pair","text":"123456"}`, `state` every five seconds, `error`, `discovered`). Commands: `hello`, `info`, `status`, `i2c`, `nets`, `net_set`, `net_clear`, `mode`, `scan`, `check`, `discover`, `touch`, `pins`, `ui`, `stream`, `reboot`, `forget_pairing`, `layout`, `idle` (`"to":"dream"`, `"orbit"`, `"clock"` or `"off"`, and `"show":true` to show it now), `power` (`"brightness":10` to `100`, `"saver":"auto"`, `"always"` or `"off"`; answers what is being saved now), `sd`, `factory_reset` (needs `"confirm":"ERASE"`). A saved password is never sent back. The JazAI DevTool uses this.

## Faces

The device decides some faces by itself: **sleepy** (on the idle screen) and **offline** (lost the PC). The PC drives the rest: `idle`, `listening`, `thinking`, `speaking`, plus `alert` (reminder bell) and `happy`. The face is drawn from simple shapes and moves smoothly from one expression to the next; text that arrives from the PC is shown as plain text only.

## Board firmware

Ready-made firmware for the **Waveshare ESP32-S3-Touch-AMOLED-1.75C** is in
[firmware/JazAI_Companion](../firmware/JazAI_Companion/README.md): build it with the **Build companion firmware**
workflow on GitHub, flash the one file it produces, set up Wi-Fi from your phone, then pair with the 6-digit code.
It is a first version and has not been tested on real hardware yet. The simulator in `src/app/ui/companion_sim.py`
is the reference for how the device should behave.
