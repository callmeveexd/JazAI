# Home Assistant (read only)

JazAI can tell you how things are at home: **is the front door closed**, **are any lights on**, **what is the living room temperature**, **home status**. It cannot turn anything on or off.

## Set it up

1. In Home Assistant open your profile page and create a **long-lived access token**.
2. In JazAI open **Settings > Home > Home Assistant...**, type the address (for example `http://homeassistant.local:8123`), paste the token and click **Connect and list devices**.
3. Tick the devices JazAI may tell you about and click **Save**. Ask using the names shown there.

## What to know

- Only ticked devices are ever mentioned. Anything else is ordinary chat.
- The token can control your whole home, even though JazAI only reads. It is stored in `%LOCALAPPDATA%\JazAI\config`, locked to your Windows account, and only sent to the address it was saved with. On Linux and macOS it is protected only by the folder's permissions.
- Plain `http` is accepted only for addresses at home (or Tailscale). Anywhere else needs `https`.
- Answers are not given to the language model and not saved to memory. A paired companion device can ask too.
- To stop: **Forget Home Assistant**, and delete the token on your Home Assistant profile page.
