#pragma once
// The shape of the compiled drawings in art.h.
#include <stdint.h>

struct ArtShape {
  uint16_t color;
  uint8_t blink;                  // 1: it closes when the face blinks
  const int16_t *points;          // frames x ART_POINTS x (x, y), in quarter pixels from the middle of a 466 drawing
  const int16_t *voice;           // the outline at full loudness, or null
};

struct ArtAnim {
  const char *name;
  uint16_t loop_ms;
  uint16_t ring;                  // colour of the edge ring
  uint8_t frames;
  const uint16_t *ms;             // when each key picture is reached
  uint8_t shapes;
  const ArtShape *shape;
};
