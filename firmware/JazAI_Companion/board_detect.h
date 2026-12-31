#pragma once
// Which board is this? Both have the same processor, so it is told apart by the touch chip on the shared I2C bus:
// a CST9217 (0x5A) on the round 1.75C, an FT3168 (0x38) or CST820 (0x15) on the watch. Nothing else on either board
// uses those addresses.
//
// Written against a small `Hw` so that a computer can test it:
//   bool answers(uint8_t address)   something answers at this I2C address
//   void reset(int pin)             hold this pin low for a moment, release it and wait for the chip to start
//
// Returns 175, 206, or 0 when no touch chip answered at all.

#include <stdint.h>

template <class Hw>
static int probeBoard(Hw &hw) {
  // Each board's own touch reset line is pulsed first. On the other board that pin is a clock the ESP32 drives itself
  // (the SD clock on the watch, the sound bit clock on the round board) and nothing is using it yet.
  for (int attempt = 0; attempt < 2; attempt++) {
    hw.reset(2);                                             // 1.75C: TP_RST
    if (hw.answers(0x5A)) return 175;
    hw.reset(9);                                             // watch: TP_RST
    if (hw.answers(0x15) || hw.answers(0x38)) return 206;
  }
  return 0;
}

// What the board found last time decides when nothing answers (a broken touch screen must not move the pins).
static inline int chooseBoard(int forced, int probed, int remembered) {
  if (forced == 175 || forced == 206) return forced;
  if (probed) return probed;
  return remembered == 206 ? 206 : 175;
}
