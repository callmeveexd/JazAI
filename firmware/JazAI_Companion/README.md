# JazAI Companion firmware

Firmware for the **Waveshare ESP32-S3-Touch-AMOLED-1.75C**. The board is JazAI's face, microphone and speaker.
The PC does the listening, thinking and speaking; the board only streams microphone sound to JazAI over Wi-Fi and
plays back what JazAI sends. Protocol: [docs/companion.md](../../docs/companion.md).

> **Status: first version, not yet tested on real hardware.** It is written from Waveshare's own example code and pin
> map for this exact board and built automatically on GitHub, but nobody has run it on a board yet. Please report what
> you see (the serial log helps, see Troubleshooting).

## Get the firmware file

1. On GitHub open **Actions > Build companion firmware > Run workflow**.
2. When it finishes, download the **JazAI-Companion-Firmware** artifact and unzip it. It holds
   `JazAI_Companion.merged.bin` (everything in one file) and a `.sha256`.

## Flash it (Windows)

1. Install the **Flash Download Tool** from Espressif (it is a zip; no install).
2. Plug the board into the PC with a USB-C data cable.
3. If the board is not found, hold **BOOT**, tap the reset/power button, then release BOOT.
4. Open the tool, choose **ESP32-S3**, **Develop**, **USB**. Add `JazAI_Companion.merged.bin` at address **0x0**, tick it,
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

Pairing is remembered. To start over, hold **BOOT** while plugging the board in (about 3 seconds).

## Using it

- Press **BOOT** once to talk. It stops by itself when you go quiet, or press BOOT again.
- Pressing BOOT while it speaks interrupts it.
- Face colours: teal waiting, green listening, amber thinking (dots), pink speaking (mouth follows the voice).
- The screen dims after 45 seconds of nothing to protect the AMOLED; any press or reply wakes it.
- Voice: the board uses whichever voice you chose in JazAI **Settings > Voice**.

The touch screen is not used yet (the BOOT button is the push-to-talk key).

## Settings in `config.h`

Microphone gain, speaker volume, how quiet counts as "finished talking", screen brightness. Change, then rebuild with
the workflow (or in Arduino IDE).

## Build it yourself (optional)

Arduino IDE with the **esp32 by Espressif** board package 3.3.x, and the library **ArduinoJson 7**. Also use Waveshare's patched copy of
**GFX Library for Arduino** (folder `examples/arduino/libraries/GFX_Library_for_Arduino` in their 1.75C repository); the
version in the Arduino library manager does not build with board package 3.3.x. Board **ESP32S3 Dev Module**, PSRAM **OPI PSRAM**, Flash size **16MB**, partition scheme **16M Flash
(3MB APP/9.9MB FATFS)**, USB CDC on boot **Enabled**. The workflow in `.github/workflows/build-firmware.yml` is the
exact recipe.

## Troubleshooting

Open the serial monitor at 115200 baud (the COM port of the board).

| What you see | What to try |
| --- | --- |
| Screen stays black | Re-flash; check the USB cable carries data. |
| "Cannot reach the PC" | Wrong PC address, or "Allow devices on my network" is off, or the firewall blocks JazAI. The PC and board must be on the same Wi-Fi (2.4 GHz). |
| Code never appears | Make sure JazAI is running and the companion link is on. |
| "Not paired" after a reinstall | The board forgets the old pairing by itself and shows a new code. |
| `speaker codec FAILED` / `microphone codec FAILED` in the log | Send me the log. The audio chips did not answer on the shared I2C bus. |
| Board hears nothing or too quietly | Raise `MIC_GAIN` in `config.h`; the log prints `mic rms` every second (speech should reach a few hundred or more). Try `MIC_CHANNEL` 1 or 2. |
| No sound from speaker | Raise `SPEAKER_VOLUME`; check that JazAI Voice is set up (Settings > Voice). |
| Sound pitched wrong | Send me the log line from JazAI; the board converts whatever sample rate the PC announces to 16 kHz. |

## Pins (1.75C)

Taken from Waveshare's `board_config/pin_config.h` for the 1.75C (the plain 1.75 board uses different pins):
display QSPI on GPIO 4-7, CLK 38, CS 12, reset 1; I2C SDA 15, SCL 14; audio MCLK 16, BCLK 9, WS 45, mic data 10,
speaker data 8, amplifier enable 46; BOOT button GPIO 0.

## Third-party code

`es7210.*`, `audio_hal.h` (Espressif, MIT-style licence in the file header) and `es8311.*`, `es8311_reg.h`
(Espressif, Apache-2.0) are Waveshare's example drivers for the two audio chips, unchanged. Libraries used:
GFX Library for Arduino (BSD, Waveshare's patched copy is downloaded at build time), ArduinoJson (MIT). The rest is part of JazAI (MIT).
