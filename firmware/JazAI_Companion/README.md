# JazAI Companion firmware

Firmware for two Waveshare boards. The board is JazAI's face, microphone and speaker.

One firmware file, `JazAI_Companion.merged.bin`, is for both. It finds out which board it is on when it starts and
remembers it.

| Board | Screen | Card slot |
| --- | --- | --- |
| **ESP32-S3-Touch-AMOLED-1.75C** (round, metal case) | 466 x 466 | no |
| **ESP32-S3-Touch-AMOLED-2.06** (watch) | 410 x 502 | micro SD, up to 32 GB (FAT32) |

The plain 1.75 (without the C) is wired differently and is not supported. The detection has not been tried on a real
board: if the screen stays dark, set `JAZAI_BOARD` in `pin_config.h` to 175 or 206 and rebuild.

The PC does the listening, thinking and speaking; the board only streams microphone sound to JazAI over Wi-Fi and
plays back what JazAI sends. Protocol: [docs/companion.md](../../docs/companion.md).

> **Status: not yet tested on real hardware.** It is written from Waveshare's own example code and pin maps for these
> exact boards, and the watch version has been started in Espressif's emulator, but nobody has run it on a board yet. Please report what
> you see (the serial log helps, see Troubleshooting).

## Get the firmware file

1. On GitHub open **Actions > Build companion firmware > Run workflow**.
2. When it finishes, download the **JazAI-Companion-Firmware** artifact and unzip it. It holds
   the firmware file and its `.sha256`. Releases carry it too.

## Flash it (Windows)

1. Install the **Flash Download Tool** from Espressif (it is a zip; no install).
2. Plug the board into the PC with a USB-C data cable.
3. If the board is not found, hold **BOOT**, tap the reset/power button, then release BOOT.
4. Open the tool, choose **ESP32-S3**, **Develop**, **USB**. Add the firmware file at address **0x0**, tick it,
   SPI speed 80 MHz, SPI mode DIO or QIO, pick the COM port, press **START**.
5. When it says FINISH, press the reset button or replug USB.

To go back to Waveshare's demo, flash their `FactoryOnly` image at 0x0 the same way.

## First start

1. The board shows **Set up JazAI Board**, a Wi-Fi name (`JazAI-Setup-xxxx`) and a password.
2. On a phone or PC join that Wi-Fi, open **http://192.168.4.1**, and enter your home Wi-Fi name, its password and your
   **PC's IP address** (Win+R, `cmd`, `ipconfig`, read "IPv4 Address"). Save; the board restarts.
3. In JazAI open **Settings > Companion**, tick **Turn on the companion link** and **Allow devices on my network**.
   Allow JazAI through the Windows firewall on private networks when asked.
4. The board shows a 6-digit code. Type it into Settings > Companion and press **Pair**. The face appears.

Pairing is remembered. To start over, switch the board on and, as soon as **JazAI** appears on the
screen, press **BOOT** and hold it for 3 seconds. (Not earlier: holding BOOT while plugging in starts the chip's flashing
mode, and the screen stays black until you unplug it.)

## Using it

- Press **BOOT** once to talk. It stops by itself when you go quiet, or press BOOT again.
- Pressing BOOT while it speaks interrupts it.
- Face colours: teal waiting, green listening, amber thinking (dots), pink speaking (mouth follows the voice). One moving face flows from each expression to the next. While it waits it blinks, looks around, winks, whistles, sways or smiles; while it listens, rings run inwards and get brighter with your voice; while it thinks, a bright bead runs around the edge.
- **Drowsy**: just before the idle screen the eyes get heavy and it yawns. When you wake it, it is startled for a moment.
- **Offline**: if the board loses the PC it shows a tired face and a crossed-out Wi-Fi symbol while it keeps trying to reconnect.
- **Reminder**: when a JazAI reminder is due, a bell rings on the screen with the reminder text. Press BOOT to put it away (otherwise it goes after 30 seconds).
- **Happy**: say thanks and it smiles for a moment.
- After 45 seconds of nothing (20 on battery) the **idle screen** shows (see below); any touch, press or reply wakes it.
- Voice: the board uses whichever voice you chose in JazAI **Settings > Voice**.

## Home screens

Swipe left or right, use **Home screen** on the settings page, or on the watch press **PWR** for a moment.

- **Face**: the big face with the last answer under it (the round board starts here).
- **Clock**: time, date, battery and Wi-Fi (the watch starts here). The time comes from the PC once the board is paired; choose 12 or 24 hours on the settings page. The digits move a little every minute to protect the AMOLED.
- **Status**: Wi-Fi, JazAI, battery and, on the watch, the memory card.
- **Words**: what you said and JazAI's answer in large letters.

A small live face on each one shows listening, thinking and speaking. On battery the screen goes dark after a
minute of nothing; touch it or press a button to wake it. Holding **PWR** for six seconds switches the watch off.

## Idle screen

After 45 seconds of nothing (20 on battery) the screen dims and shows one of these. Choose it with **Idle screen** on the settings page;
**Show idle screen** there shows it at once.

- **Dream** (the default): the face falls asleep and floats under a night sky with twinkling stars and the odd shooting star, with the time below.
- **Orbit**: a small planet and its moon go round the edge once a minute, with the time in the middle.
- **Clock**: only the time and date. Uses the least power.
- **Off**: the screen goes dark.

Everything on it keeps drifting, which protects the AMOLED. It also shows a battery at 15% or less, and "JazAI is away" when
the PC cannot be reached. `IDLE_DIM_MS` in `config.h` changes when it comes.

## Brightness and battery

**Brightness** on the settings page goes from 10% to 100% (70% at first). The idle screen uses a fifth of it. On an AMOLED
the screen is a large part of what the battery gives, so a lower brightness helps the most.

**Battery saver** is **Auto** (works only on battery, the default), **Always** or **Off**. While it works:

- the idle screen comes after 20 seconds instead of 45, and the screen goes dark after 60 seconds;
- the Wi-Fi sleeps between signals from the router and the processor slows down, but only while nothing is happening. When you
  talk or JazAI speaks, everything runs at full speed;
- when the PC cannot be reached and the screen is dark, it tries every 30 seconds instead of every 3.

With the saver **Off**, on battery the screen goes dark after three minutes; on the cable it never does. In every setting the
display itself sleeps while the screen is dark, the speaker amplifier is on only while JazAI speaks, the settings page closes
after two minutes without a touch, and pressing a button, touching the screen, a reminder or an answer wakes the device.
**Orbit** and **Dream** redraw more than **Clock**; **Off** uses the least.

These are the rules, not measured figures: how many hours a battery lasts has not been measured on a real board.

## Memory card (watch)

Put in a card before switching on, or tap **Memory card** on the settings page after putting one in. The board writes
only `jazai/events.log` (at most about 1 MB in two files): things like "paired" or "cannot reach the PC" with the time.
It never writes what you say, JazAI's answers, passwords or the pairing code, and it never formats a card. Cards larger
than 32 GB must be formatted as FAT32 first.

## Touch screen and the settings page

The BOOT button is still the push-to-talk key. The touch screen opens the **settings page**: tap the small gear at the
bottom of the face, or hold **BOOT** for two seconds, or say "hey jaz open settings" (needs the link to the PC). Drag to
scroll; tap a row to use it; hold a **+** or **-** to repeat it. The page has:

- **Brightness**, **Battery saver**, the home and idle screens, and the clock;
- the network in use, and **Automatic** (try your saved networks in turn) or one fixed network;
- up to four saved networks: home Wi-Fi, PC hotspot, phone hotspot (through a secure tunnel), or the board's own Wi-Fi;
- the JazAI **port**, the **volume**, and **Check access point**, which tests every saved network and says which is best;
- **Edit networks on phone**, which opens the setup page (names and passwords are typed there, not on the board).

Full explanation, including the phone path and direct links: [docs/companion-phone.md](../../docs/companion-phone.md).
The touch driver is written from Waveshare's example for this board and has **not been tried on a real board**. If a tap
lands in the wrong place or the page scrolls the wrong way, change `TOUCH_MIRROR_X` / `TOUCH_MIRROR_Y` in `config.h`.

## Settings in `config.h`

Microphone gain, speaker volume, how quiet counts as "finished talking", screen brightness. Change, then rebuild with
the workflow (or in Arduino IDE).

## Build it yourself (optional)

Arduino IDE with the **esp32 by Espressif** board package 3.3.x, and the library **ArduinoJson 7**. Also use Waveshare's patched copy of
**GFX Library for Arduino** (folder `examples/arduino/libraries/GFX_Library_for_Arduino` in their 1.75C repository); the
version in the Arduino library manager does not build with board package 3.3.x. The touch screen also needs **SensorLib**
(folder `examples/arduino/libraries/SensorLib` in the same repository; the build workflow copies it). Board **ESP32S3 Dev Module**, PSRAM **OPI PSRAM**, Flash size **16MB**, partition scheme **16M Flash
(3MB APP/9.9MB FATFS)**, USB CDC on boot **Enabled**. The workflow in `.github/workflows/build-firmware.yml` is the
exact recipe. Leave `JAZAI_BOARD` at 0 to build for both boards.

## USB debugging (JazAI DevTool)

The JazAI DevTool is a separate Windows tool that is not part of this repository yet. With the board on the USB-C
cable, start it on the PC. It finds the board by itself, shows the
live log with plain-language findings, checks the hardware (display, touch, microphone and speaker chips, Wi-Fi,
memory), and can send your Wi-Fi to the board so the board joins it and shows its pairing code with no typing on the
board. On a Home Wi-Fi the board finds JazAI by itself (the PC address is `auto`). The board speaks a small command
language on the cable; each command is one line of JSON and each answer starts with `@` (see `devproto.h`). The commands
work only over the cable.

## Troubleshooting

Open the serial monitor at 115200 baud (the COM port of the board).

| What you see | What to try |
| --- | --- |
| Screen stays black | Unplug it and plug it in again without touching BOOT. Then re-flash; check the USB cable carries data. |
| "Cannot reach the PC" | Wrong PC address, or "Allow devices on my network" is off, or the firewall blocks JazAI. The PC and board must be on the same Wi-Fi (2.4 GHz). |
| Code never appears | Make sure JazAI is running and the companion link is on. |
| "Not paired" after a reinstall | The board forgets the old pairing by itself and shows a new code. |
| Touch does nothing, or the log says `touch controller not found` | The gear and page need SensorLib in the build (see above) and the touch chip answering at 0x5A. The BOOT hold (two seconds) opens the same page without touch. |
| Taps land mirrored | Flip `TOUCH_MIRROR_X` and/or `TOUCH_MIRROR_Y` in `config.h`. |
| `speaker codec FAILED` / `microphone codec FAILED` in the log | Send me the log. The audio chips did not answer on the shared I2C bus. |
| Board hears nothing or too quietly | Raise `MIC_GAIN` in `config.h`; the log prints `mic rms` every second (speech should reach a few hundred or more). Try `MIC_CHANNEL` 1 or 2. |
| No sound from speaker | Raise `SPEAKER_VOLUME`; check that JazAI Voice is set up (Settings > Voice). |
| Sound pitched wrong | Send me the log line from JazAI; the board converts whatever sample rate the PC announces to 16 kHz. |

## Pins (1.75C)

Taken from Waveshare's `board_config/pin_config.h` for the 1.75C (the plain 1.75 board uses different pins):
display QSPI on GPIO 4-7, CLK 38, CS 12, reset 1; I2C SDA 15, SCL 14; audio MCLK 16, BCLK 9, WS 45, mic data 10,
speaker data 8, amplifier enable 46; BOOT button GPIO 0; touch controller CST9217 on the same I2C bus (address 0x5A), interrupt GPIO 11, reset GPIO 2.

## Pins (2.06 watch)

From Waveshare's `board_config/pin_config.h` and audio example for the 2.06: display QSPI on GPIO 4-7, CLK 11, CS 12,
reset 8, column offset 22; I2C SDA 15, SCL 14; audio MCLK 16, BCLK 41, WS 45, mic data 42, speaker data 40, amplifier
enable 46; touch interrupt GPIO 38, reset GPIO 9 (FT3168/FT6146 at 0x38 or CST820 at 0x15); micro SD CLK 2, CMD 1, D0 3,
D3 17; BOOT GPIO 0; PWR GPIO 10.

## Third-party code

`es7210.*`, `audio_hal.h` (Espressif, MIT-style licence in the file header) and `es8311.*`, `es8311_reg.h`
(Espressif, Apache-2.0) are Waveshare's example drivers for the two audio chips, unchanged. Libraries used:
GFX Library for Arduino (BSD, Waveshare's patched copy is downloaded at build time), ArduinoJson (MIT). The rest is part of JazAI (MIT).
