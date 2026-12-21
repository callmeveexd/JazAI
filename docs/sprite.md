# The JazAI orb

An original animated character for JazAI, drawn with Qt only (no images, no extra packages).

- **In the Chat page header:** the **Show orb / Show ring** button switches between the status ring and the orb.
- **On your desktop:** **Pop out** opens the orb as its own small window. Drag it anywhere; it stays on top by default and shows the latest reply as a caption that fades after a few seconds.
- **Right-click the orb:** Small / Medium / Large, Always on top, Show JazAI window, Hide sprite. Double-click brings the JazAI window forward.
- It shows the same states as the ring: ready, listening, thinking, speaking, offline (eyes, mouth and glow change).
- Settings (position, size, always on top, whether it was open, ring or orb) are in `%LOCALAPPDATA%\JazAI\config\sprite.json`. If it was open when you closed JazAI, it opens again next time.
- Animation timers run only while the orb is visible, slowly when idle, and not at all when offline.

## Quick chat

Click the orb (without dragging) to open a small chat panel next to it: type a message and press Enter, or hold Talk to speak. The reply shows in the panel. It works while the main JazAI window is minimized. Esc or another click closes it; double-click the orb opens the main window.
