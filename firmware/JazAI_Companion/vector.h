#pragma once
// Draws the compiled drawings (art.h) on a screen of any size and shape. The 466 x 466 drawing is scaled to the
// shorter side of the screen and centred; the ring follows the edge of the glass, round or rectangular.
//
// The canvas only needs fillRect(), drawCircle() and drawRoundRect(), so the same code runs on a computer in the tests.
#include <math.h>
#include "art.h"

struct ArtScreen { int w, h; bool round; int corner; };   // corner: radius of a rectangular glass's corners, in pixels

static inline float artScale(const ArtScreen &s) { return (s.w < s.h ? s.w : s.h) / 466.0f; }

// Which two key pictures the clock is between, and how far (0..1, easing in and out).
static inline void artWhen(const ArtAnim &a, uint32_t ms, int &from, int &to, float &k) {
  uint32_t u = ms % a.loop_ms;
  from = 0;
  while (from + 1 < a.frames && a.ms[from + 1] <= u) from++;
  to = (from + 1) % a.frames;
  uint32_t end = from + 1 < a.frames ? a.ms[from + 1] : a.loop_ms;
  k = (float)(u - a.ms[from]) / (float)(end - a.ms[from]);
  k = k * k * (3 - 2 * k);
}

// Fills one closed outline, row by row.
template <class Canvas>
static void artFill(Canvas &c, const float *x, const float *y, int n, int height, uint16_t color) {
  float lo = y[0], hi = y[0];
  for (int i = 1; i < n; i++) { if (y[i] < lo) lo = y[i]; if (y[i] > hi) hi = y[i]; }
  int first = (int)ceilf(lo - 0.5f), last = (int)floorf(hi - 0.5f);
  if (first < 0) first = 0;
  if (last >= height) last = height - 1;
  for (int row = first; row <= last; row++) {
    float at = row + 0.5f, cross[ART_POINTS];
    int m = 0;
    for (int i = 0, j = n - 1; i < n; j = i++) {
      if ((y[i] <= at) == (y[j] <= at)) continue;
      float v = x[i] + (at - y[i]) * (x[j] - x[i]) / (y[j] - y[i]);
      int p = m++;
      while (p > 0 && cross[p - 1] > v) { cross[p] = cross[p - 1]; p--; }
      cross[p] = v;
    }
    for (int i = 0; i + 1 < m; i += 2) {
      int a = (int)floorf(cross[i] + 0.5f), b = (int)floorf(cross[i + 1] + 0.5f);
      if (b > a) c.fillRect(a, row, b - a, 1, color);
    }
  }
}

template <class Canvas>
static void artRing(Canvas &c, const ArtScreen &s, uint16_t color) {
  float k = artScale(s);
  int thick = (int)(4 * k + 0.5f), in = (int)(15 * k + 0.5f);
  if (thick < 1) thick = 1;
  for (int i = 0; i < thick; i++) {
    int d = in + i;
    if (s.round) c.drawCircle(s.w / 2, s.h / 2, (s.w < s.h ? s.w : s.h) / 2 - d, color);
    else c.drawRoundRect(d, d, s.w - 2 * d, s.h - 2 * d, s.corner > d ? s.corner - d : 0, color);
  }
}

// Draws animation `which` as it is at `ms`. level: loudness 0..1. blink: 1 = eyes open, near 0 = shut.
template <class Canvas>
static void artDraw(Canvas &c, const ArtScreen &s, int which, uint32_t ms, float level = 0, float blink = 1) {
  if (which < 0 || which >= ART_COUNT) which = 0;
  const ArtAnim &a = ART[which];
  int from, to;
  float k;
  artWhen(a, ms, from, to, k);
  level = level < 0 ? 0 : level > 1 ? 1 : level;
  float scale = artScale(s) / ART_UNIT;
  artRing(c, s, a.ring);
  for (int n = 0; n < a.shapes; n++) {
    const ArtShape &sh = a.shape[n];
    const int16_t *p = sh.points + from * ART_POINTS * 2, *q = sh.points + to * ART_POINTS * 2;
    float x[ART_POINTS], y[ART_POINTS], mid = 0;
    for (int i = 0; i < ART_POINTS; i++) {
      float px = p[2 * i] + (q[2 * i] - p[2 * i]) * k, py = p[2 * i + 1] + (q[2 * i + 1] - p[2 * i + 1]) * k;
      if (sh.voice && level > 0) { px += (sh.voice[2 * i] - px) * level; py += (sh.voice[2 * i + 1] - py) * level; }
      x[i] = s.w / 2.0f + px * scale;
      y[i] = s.h / 2.0f + py * scale;
      mid += y[i];
    }
    if (sh.blink && blink < 1) {
      mid /= ART_POINTS;
      for (int i = 0; i < ART_POINTS; i++) y[i] = mid + (y[i] - mid) * (blink < 0.08f ? 0.08f : blink);
    }
    artFill(c, x, y, ART_POINTS, s.h, sh.color);
  }
}
