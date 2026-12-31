# Companion: networks, direct links and the phone hotspot path

The board can save **up to four networks** and keep working when one of them is not available. You set them up on the board's own page (Settings page, **Edit networks on phone**) and choose **Automatic** (try each in turn, after 30 seconds without reaching the PC) or one fixed network.

| Network type | When to use it | The PC address on it |
| --- | --- | --- |
| **Home Wi-Fi** | The usual case. | The PC's address on that network, for example `192.168.1.20` (run `ipconfig` on the PC). |
| **PC hotspot** | No router, no phone: the PC is the Wi-Fi. | Turn on **Mobile hotspot** in Windows (Settings > Network). The board joins it and the PC is `192.168.137.1`. |
| **Board Wi-Fi** | Nothing else around: the board makes its own Wi-Fi and the PC joins it. | The board's page shows its name and password. After the PC joins, the PC is normally `192.168.4.2`. |
| **Phone hotspot** | Away from home: the board uses your phone's cellular data. | A secure internet address (below), port `443`. |

All of these use the same WebSocket link and the same pairing as before. In JazAI, tick **Allow devices on my network** (the PC hotspot and board Wi-Fi are networks like any other). Windows may ask about the firewall; allow **private** networks.

The board only does **2.4 GHz** Wi-Fi. Phones often default to 5 GHz for hotspots: on iPhone turn on **Settings > Personal Hotspot > Maximize Compatibility**; on Android set the hotspot **AP band** to 2.4 GHz.

## Check access point

On the board's Settings page, **Check access point** pauses the link, scans for Wi-Fi, and for each saved network (except the board's own) tries to join it and to reach JazAI. It ranks them: signal strength (up to 50 points), how fast JazAI answered (up to 40), and a small bonus for networks that are free and nearby (a phone hotspot gets none because it costs cellular data). A network that cannot reach JazAI is listed with the reason ("not in range", "could not join", "JazAI not found") and never wins. **Use best** switches to the winner. The check takes up to about 15 seconds per network and the face and voice are off meanwhile. The board's own Wi-Fi is not tested (it needs the PC to join it first).

## The phone hotspot path (cellular)

An ESP32 cannot run Tailscale itself, so the board does not join your Tailscale network. Instead:

1. The board joins your phone's hotspot like any Wi-Fi.
2. It reaches your PC at a public `wss://` address that **Tailscale Funnel** provides for your PC.
3. The connection is encrypted and the board checks the certificate against the Let's Encrypt roots stored in `tls_roots.h` (it refuses anything else). It also needs the correct date, which it gets over the internet (NTP) once connected.

### What it exposes (read this first)

Tailscale Funnel makes one port of your PC reachable from **anywhere on the internet**, not only your devices. JazAI protects it like this:

- It is **off by default** and uses a **separate port** (3921 by default) that only listens on this computer; the Funnel forwards to it.
- Over it, **only boards you already paired on your own network** can connect (with their secret token). **No new pairing is possible**, so someone who finds the address cannot pair.
- After **5 wrong or missing tokens within 10 minutes** the internet path shuts for 15 minutes. (This also means a stranger who keeps trying can keep it shut; it cannot let them in.)
- It carries the same data as the home link: what you say to the board and what JazAI says back. Phone data use is roughly 2 to 3 MB for each minute of talking (your voice up, its voice back).

If that is more exposure than you want, do not turn the phone path on.

### Set it up

1. On the PC install Tailscale, sign in, and in the Tailscale admin console enable **HTTPS certificates** and allow **Funnel** for this PC (Tailscale's page on Funnel explains both).
2. In JazAI, **Settings > Internet Access > Companion > Companion network**, tick **Allow the phone hotspot path**. It shows the three commands.
3. In a PowerShell window run the **start** command (`tailscale funnel --bg 3921`). `tailscale funnel status` shows your public name, like `pc-name.tail1234.ts.net`. (Public ports are limited to 443, 8443 and 10000; Funnel uses 443 by default.)
4. On the board, **Edit networks on phone**: add a **Phone hotspot** network with your hotspot's name and password, PC address = that Tailscale name, port 443.
5. With the board paired at home first (pairing never works over the internet), switch it off your home Wi-Fi or choose the phone hotspot network. It should show Connected.

To stop: run `tailscale funnel reset`, or untick the box in JazAI.

Not verified: that Funnel forwards WebSocket connections end to end. Tailscale's page does not say. Try it before relying on it.

## Voice

Say "hey jaz open settings" to the board (press BOOT first, as for any request). This is understood by the PC with fixed rules, so it needs the link to the PC. Without the link, touch the gear icon or hold BOOT for two seconds.

## Not done yet

- A phone app that relays over Bluetooth (needs real iPhone and Android apps).
- Typing text on the board itself: names and passwords are entered on the phone page, the port and choices on the board.
