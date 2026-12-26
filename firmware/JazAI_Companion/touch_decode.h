#pragma once
// Reads the finger position out of the five bytes at register 0x02 of an FT3168/FT6146 or CST820. Plain C++.
#include <stdint.h>

static inline bool touchDecode(const uint8_t *b, int width, int height, int &x, int &y) {
  int fingers = b[0] & 0x0F, event = b[1] >> 6;                  // event 0 = down, 1 = up, 2 = still touching, 3 = nothing
  if (fingers < 1 || fingers > 2 || event == 1 || event == 3) return false;
  int px = ((b[1] & 0x0F) << 8) | b[2], py = ((b[3] & 0x0F) << 8) | b[4];
  if (px >= width + 40 || py >= height + 40) return false;       // nonsense (a bus error reads as all ones)
  x = px >= width ? width - 1 : px;
  y = py >= height ? height - 1 : py;
  return true;
}

// Was that a swipe to the side? Returns -1 (finger went left), +1 (right) or 0.
static inline int swipeSide(int startX, int startY, int endX, int endY) {
  int dx = endX - startX, dy = endY - startY, ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
  if (ax < 70 || ax * 2 < ay * 3) return 0;
  return dx < 0 ? -1 : 1;
}
