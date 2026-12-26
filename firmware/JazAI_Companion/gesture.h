#pragma once
// Turns raw touch samples into taps and drags. Plain C++ (no Arduino calls), tested on a computer.
// Feed it one sample per loop: update(isDown, x, y, nowMs). It returns what happened at that moment.

#include <stdint.h>
#include <stdlib.h>

enum GestureKind { G_NONE = 0, G_TAP, G_DRAG, G_PRESS, G_RELEASE };

struct GestureEvent {
  GestureKind kind;
  int x, y;        // for TAP: where it landed. For DRAG: the current finger position
  int dy;          // for DRAG: how far the finger moved up (negative) or down (positive) since the last event
};

struct Gesture {
  bool down = false;
  bool dragging = false;
  int startX = 0, startY = 0, lastY = 0, curX = 0, curY = 0;
  uint32_t startMs = 0;

  static const int SLOP = 12;            // pixels the finger may wobble and still be a tap
  static const uint32_t TAP_MS = 700;    // longer than this is a hold, not a tap

  GestureEvent update(bool isDown, int x, int y, uint32_t now) {
    GestureEvent e = {G_NONE, x, y, 0};
    if (isDown && !down) {
      down = true; dragging = false; startX = curX = x; startY = lastY = curY = y; startMs = now;
      e.kind = G_PRESS; e.x = x; e.y = y;
      return e;
    }
    if (isDown && down) {
      curX = x; curY = y;
      if (!dragging && (abs(x - startX) > SLOP || abs(y - startY) > SLOP)) { dragging = true; lastY = startY; }
      if (dragging) {
        e.kind = G_DRAG; e.dy = y - lastY; lastY = y;
        if (e.dy == 0) e.kind = G_NONE;
      }
      return e;
    }
    if (!isDown && down) {
      down = false;
      bool wasDrag = dragging;
      dragging = false;
      if (!wasDrag && now - startMs <= TAP_MS) { e.kind = G_TAP; e.x = startX; e.y = startY; return e; }
      e.kind = G_RELEASE;
      return e;
    }
    return e;
  }
};
