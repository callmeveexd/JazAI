# JazAI Imager

A Windows program that gets JazAI's other devices ready. Each device gets its own purpose and its own choices.

| Page | What it does |
| --- | --- |
| **Raz card** | Takes the official Raspberry Pi OS Lite (64-bit), adds [JazAI Raz](../raz/README.md) and your choices, and writes a memory card or saves an image file. |
| **Companion board** | Writes JazAI's firmware on a Waveshare ESP32-S3 1.75C or 2.06 over USB, then sends it your Wi-Fi, home screen, idle screen and battery choices. |

> **Status: not tried with a real card, Pi or board yet.** The image it makes has been checked on Linux with the usual disk tools.

## Get it

Build it on Windows with `powershell -ExecutionPolicy Bypass -File tools\build_imager.ps1`; the exe appears in `JazAI-Releases`.
From the source, in a PowerShell window opened as administrator, in this folder:
`pip install PySide6-Essentials requests pyserial esptool`, then `python -m jazai_imager`.

## Keep in mind

- **Writing a card erases it.** Only USB and SD disks between 7 GB and 2 TB are offered, never the one Windows runs from, but a USB backup drive can be on the list too. Read the name and the size.
- The card is read back after writing. It needs 4 GB free on your PC for a while.
- The Pi needs internet on its first start. If that fails, it tries again each minute and at every start.
- With **Work for the PC** or **Home base** the Pi runs Ollama's own installer from ollama.com on its first start.
- The card holds a form of your login password that cannot be read back, the key of your Wi-Fi, and the key for your PC. The key for your PC is taken off the readable part of the card on the first start; the Wi-Fi key stays. Treat a card or a saved image like a house key.
- Run the Imager as the Windows user who uses JazAI, or the pairing ends up with the other user.
- Boards are written by [esptool](https://github.com/espressif/esptool), a separate program under the GPL.
