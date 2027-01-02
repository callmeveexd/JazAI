# JazAI Raz

JazAI Raz is for Raspberry Pi interaction to and from your computer with the UI.

A Raspberry Pi 4 or 5 (4 GB or 8 GB) with no desktop becomes JazAI's home base station. You reach it with SSH, from a
web page on your PC or phone, or with a companion board.

| Your PC | Who answers | Voice | Memory |
| --- | --- | --- | --- |
| On and paired | JazAI on the PC, with its own model | Yes, through the PC | The PC's |
| Off | A small model on the Pi (`qwen3.5:0.8b` on 4 GB, `qwen3.5:2b` on 8 GB) | No, typed only | None |

## What it does is up to you

| Choice | What it means |
| --- | --- |
| `jobs` Work for the PC | JazAI gives its sub tasks to Raz, so the PC stays free. A Pi is slower than most PCs. |
| `home` Home base | Raz answers by itself while the PC is off, and companion boards can connect to it. |
| `memory` Share memory | What you tell it while the PC is off waits on its card (your words only, at most 500 messages, not encrypted) and then goes into the PC's memory. |
| `face` Face and voice | Not ready yet. |

Choose in the Imager, on the web page under **What this Raz does**, or with `jazai-raz use jobs home memory`.

## Make a card with the JazAI Imager

[The Imager](../imager/README.md) writes the card, sets up Wi-Fi and your login, and pairs Raz with JazAI on that PC. Put the card in, switch the Pi on, and wait for its web page. To follow along: `journalctl -fu jazai-raz-firstboot`.

## Or by hand

1. With **Raspberry Pi Imager**, write **Raspberry Pi OS Lite (64-bit)** to a card. In its settings give the Pi a name,
   your user, your Wi-Fi, and switch **SSH** on.
2. From your PC, in the folder that holds your unzipped release or clone of JazAI (here called `JazAI`):
   `scp -r JazAI/raz JazAI/src user@raspberrypi.local:`
3. `ssh user@raspberrypi.local`, then `bash raz/setup.sh`.
4. It prints the web page's address and access key.

## Connect your PC

In JazAI on the PC: **Settings > Internet Access > Companion**, turn the link on and tick **Allow devices on my network**.
Raz finds the PC and shows a 6-digit code on its web page; type it into JazAI. If it does not find the PC: `jazai-raz pair-pc 192.168.1.20`
with your PC's address.

| Connection | What to know |
| --- | --- |
| Wi-Fi or a router | Nothing else to do. |
| Ethernet cable straight into the PC | Both make up an address when nobody hands one out. That takes a minute or two. Windows may call it an unidentified, public network: set it to private, or its firewall blocks Raz. |
| USB-C | Needs Raspberry Pi OS from 20 October 2025 or later and, on Windows, [Raspberry Pi's USB driver](https://github.com/raspberrypi/rpi-usb-gadget/releases). Turned on in the Imager, or with `sudo rpi-usb-gadget on`. The Pi gets its power from the PC too, and many PC ports are too weak for a Pi 4 or 5 under load. |

## Companion boards

Give the board the Pi's address (port 3920). It shows a 6-digit code; type it on the Raz web page.

## Commands

`jazai-raz status`, `jazai-raz key`, `jazai-raz use ...`, `jazai-raz pair-pc [ADDRESS]`, `jazai-raz forget-pc`, `jazai-raz forget-memories`. Log: `journalctl -u jazai-raz`.

## Keep in mind

- For your **home network only**. The web page and the links are plain, unencrypted HTTP/WebSocket. Do not forward the
  ports on your router. For more privacy, use an SSH tunnel: `ssh -L 3930:localhost:3930 user@raspberrypi.local`.
- The web page needs the access key; five wrong tries lock that address out for 15 minutes.
- Raz has not been tried on a real Raspberry Pi yet.
