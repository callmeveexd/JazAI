# Home Assistant

JazAI can tell you how things are at home: **is the front door closed**, **are any lights on**, **what is the living room temperature**, **home status**. It can change things only where you allow it (below).

## Set it up

1. In Home Assistant open your profile page and create a **long-lived access token**.
2. In JazAI open **Settings > Internet Access > Home > Home Assistant...**, type the address (for example `http://homeassistant.local:8123`), paste the token and click **Connect and list devices**.
3. Tick the devices JazAI may tell you about and click **Save**. Ask using the names shown there.

## What to know

- Only ticked devices are ever mentioned. Anything else is ordinary chat.
- The token can control your whole home, whatever you tick in JazAI. It is stored in `%LOCALAPPDATA%\JazAI\config`, locked to your Windows account, and only sent to the address it was saved with. On Linux and macOS it is protected only by the folder's permissions.
- Plain `http` is accepted only for addresses at home (or Tailscale). Anywhere else needs `https`.
- Answers are not given to the language model and not saved to memory. A paired companion device can ask too.
- To stop: **Forget Home Assistant**, and delete the token on your Home Assistant profile page.

## Changing things

Open **Settings > Internet Access > Home > What JazAI may control** and tick devices. Then say, for example: **turn off the kitchen light**, **turn off all the lights**, **lock the front door**, **open the garage door**, **set the thermostat to 20**, **arm the alarm home**, **disarm the alarm**, **run movie night**.

- JazAI asks the first time for each device and action. **Settings > Folder Access > Commands** can forget those answers.
- Locks, alarms, doors, gates, heating, cooling, scenes and scripts are asked about **every time**, on the PC. A companion device cannot change them.
- Switches and fans whose names suggest one of those are treated the same. A switch can power anything, so tick **Ask every time** for any that matters.
- A question left open for more than a minute does nothing.
- After sending, JazAI checks the state and says what Home Assistant reports. It never sends an action twice by itself.
- JazAI keeps no lock or alarm codes: use Home Assistant for devices that need one.
