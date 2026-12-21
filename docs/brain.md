# Brain window

The **Brain** page draws JazAI's memory as a map. It reads the memories straight from the local Hindsight service,
so it needs no Node.js and no web component.

- It opens the brain JazAI is currently using. Each dot is a memory; lines join related memories (similar meaning,
  shared people or things). Time-order links are hidden by default (tick **Show time links**).
- The chat is laid over the map and is the same conversation as the Chat page. **Hide** collapses it.
- **Brains** (top left) lists every brain Hindsight holds. Tick another brain to draw it together with the current one,
  each in its own colour. Dashed gold lines join the same memory, or the same person or thing, found in two brains.
- Hover or click a dot to read the memory; scroll to zoom, drag to move, double-click to fit the whole map.

Combining brains is a view only: it never copies, changes or deletes memories in any brain.

Up to 300 memories per brain are drawn. The old Node-based Brain Dashboard is no longer started automatically; set
`JAZAI_DASHBOARD=1` before starting JazAI to run it as before (needs Node.js).
