# Companion link

A companion is a small device that is JazAI's face: a round screen, a microphone and a speaker. It talks to JazAI
running on your PC over Wi-Fi. **The PC does the listening, thinking and speaking**; the device only sends microphone
sound and plays the sound and face states it receives. Nothing leaves your network.

JazAI includes a **simulator** (a round animated face in a window) so you can try everything without hardware.

## Turn it on and pair

1. **Settings > Companion**, tick **Turn on the companion link**. It is off by default and listens on this computer only.
   For a real board, also tick **Allow devices on my network**.
2. Start pairing on the device. **The device shows a 6-digit code on its own screen.**
3. Type that code into **Settings > Companion** and press **Pair**. (You can type it first too; it is remembered for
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
| `{"type":"ping"}` | Answered with `{"type":"pong"}`. |

**PC to device**

| Message | Meaning |
| --- | --- |
| `{"type":"pairing","state":"waiting"}` | The code was accepted as a request; show it and wait for the user to type it into JazAI. |
| `{"type":"welcome","name":"Friday","protocol":1,"token":"..."}` | Accepted. `token` is sent only when pairing; store it and send it in `hello` from then on. |
| `{"type":"state","value":"idle"}` | Face state: `idle`, `listening`, `thinking`, `speaking`. |
| `{"type":"transcript","text":"..."}` | What JazAI heard (empty text means it did not catch anything). |
| `{"type":"reply","text":"..."}` | The written answer, for captions. |
| `{"type":"speak_start","rate":24000}` | Speech sound follows. |
| binary frames | Speech sound: 16-bit signed little-endian mono at `rate`, in pieces of up to 8192 bytes. |
| `{"type":"speak_end"}` | Speech finished. |
| `{"type":"error","message":"..."}` | Something went wrong; the message is safe to show. |

## Board firmware

Ready-made firmware for the **Waveshare ESP32-S3-Touch-AMOLED-1.75C** is in
[firmware/JazAI_Companion](../firmware/JazAI_Companion/README.md): build it with the **Build companion firmware**
workflow on GitHub, flash the one file it produces, set up Wi-Fi from your phone, then pair with the 6-digit code.
It is a first version and has not been tested on real hardware yet. The simulator in `src/app/ui/companion_sim.py`
is the reference for how the device should behave.
