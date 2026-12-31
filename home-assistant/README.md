# Talk to JazAI from Home Assistant

This adds JazAI to [Home Assistant](https://www.home-assistant.io) as a conversation agent for **Assist**. What you
type or say to Assist goes to JazAI on your PC, and JazAI's answer comes back. It uses JazAI's companion link, so
JazAI itself needs no change.

## Install

1. Copy the folder `custom_components/jazai` into your Home Assistant `config` folder, so that
   `config/custom_components/jazai/manifest.json` exists. Restart Home Assistant.
2. In JazAI, **Settings > Internet Access > Companion**: turn on the companion link and tick **Allow devices on my network**.
3. In Home Assistant, **Settings > Devices & services > Add integration > JazAI**. Enter the PC's address and port 3920.
4. Home Assistant shows a 6-digit code. Type it into JazAI, **Settings > Internet Access > Companion**, and press **Pair**.
5. **Settings > Voice / Persona > Voice assistants**: choose **JazAI** as the conversation agent of an assistant. Turn on
   **Prefer handling commands locally** so Home Assistant still handles its own device commands.

## Before you turn it on

- Anyone who can use that assistant, including through remote access to your Home Assistant, can ask JazAI things,
  and JazAI may answer from what it remembers about you.
- The link between Home Assistant and the PC is **not encrypted**. Use it only on a home network you trust.
- JazAI treats Home Assistant like a companion device. It cannot be used to unlock doors and the like through JazAI.
- The PC has to be on, with JazAI running.
- To remove access: **Forget all paired devices** in JazAI (this unpairs your other devices too).

Tested with Home Assistant 2026.10.4 and JazAI's companion link with a stand-in for the language model. Not yet
tested on a real home installation or with a voice satellite.
