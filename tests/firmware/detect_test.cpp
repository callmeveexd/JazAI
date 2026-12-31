// Board detection, run on a computer with stand-in boards.
#include <stdio.h>
#include "board_detect.h"

struct FakeHw {
  int board;                 // what is really there: 175, 206 or 0 (touch chip broken or asleep)
  uint8_t touch;             // the address its touch chip has
  int ownReset;              // the pin that wakes it
  int sleepyResets;          // answers only after this many resets of its own pin
  int resets = 0, last = -1;
  bool answers(uint8_t a) const { return board && a == touch && last == ownReset && resets >= sleepyResets; }
  void reset(int pin) { last = pin; if (pin == ownReset) resets++; }
};

static int failures = 0;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d\n", __LINE__); failures++; } } while (0)

int main() {
  { FakeHw h{175, 0x5A, 2, 1}; CHECK(probeBoard(h) == 175); }
  { FakeHw h{206, 0x38, 9, 1}; CHECK(probeBoard(h) == 206); }        // FT3168
  { FakeHw h{206, 0x15, 9, 1}; CHECK(probeBoard(h) == 206); }        // CST820
  { FakeHw h{206, 0x15, 9, 2}; CHECK(probeBoard(h) == 206); }        // slow to wake: second round
  { FakeHw h{0, 0, 0, 0};      CHECK(probeBoard(h) == 0); }
  CHECK(chooseBoard(0, 206, 175) == 206);            // what is found wins over what was remembered
  CHECK(chooseBoard(0, 0, 206) == 206);              // broken touch: keep the last board
  CHECK(chooseBoard(0, 0, 0) == 175);
  CHECK(chooseBoard(206, 175, 175) == 206);          // forced when built
  if (!failures) printf("OK\n");
  return failures ? 1 : 0;
}
