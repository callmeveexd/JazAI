# JazAI Raz

JazAI Raz is for Raspberry Pi interaction to and from your computer with the UI.

A Raspberry Pi 4 or 5 (4 GB or 8 GB) with no desktop becomes JazAI's home base station. You reach it with SSH, from a
web page on your PC or phone, or with a companion board.

| Your PC | Who answers | Voice | Memory |
| --- | --- | --- | --- |
| On and paired | JazAI on the PC, with its own model | Yes, through the PC | The PC's |
| Off | A small model on the Pi (`qwen3.5:0.8b` on 4 GB, `qwen3.5:2b` on 8 GB) | No, typed only | None |

## Put it on a Pi

1. With **Raspberry Pi Imager**, write **Raspberry Pi OS Lite (64-bit)** to a card. In its settings give the Pi a name,
   your user, your Wi-Fi, and switch **SSH** on. (There is no special JazAI image.)
2. From your PC, in the folder that holds your unzipped release or clone of JazAI (here called `JazAI`):
   `scp -r JazAI/raz JazAI/src user@raspberrypi.local:`
3. `ssh user@raspberrypi.local`, then `bash raz/setup.sh`.
4. It prints the web page's address and access key.

## Connect your PC

In JazAI on the PC: **Settings > Internet Access > Companion**, turn the link on and tick **Allow devices on my network**. On the Pi:
`jazai-raz pair-pc 192.168.1.20` (your PC's address), then type the code it shows into JazAI.

## Companion boards

Give the board the Pi's address (port 3920). It shows a 6-digit code; type it on the Raz web page.

## Commands

`jazai-raz status`, `jazai-raz key`, `jazai-raz pair-pc ADDRESS`, `jazai-raz forget-pc`. Log: `journalctl -u jazai-raz`.

## Keep in mind

- For your **home network only**. The web page and the links are plain, unencrypted HTTP/WebSocket. Do not forward the
  ports on your router. For more privacy, use an SSH tunnel: `ssh -L 3930:localhost:3930 user@raspberrypi.local`.
- The web page needs the access key; five wrong tries lock that address out for 15 minutes.
- Raz has not been tried on a real Raspberry Pi yet.
