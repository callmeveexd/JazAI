#pragma once
// The idle screen: what the device shows after a while of nothing. Everything on it keeps moving slowly, which is nice
// to look at and also protects the AMOLED from burnt-in pictures.
//
//   Dream   the face sleeps and floats under a night sky, with the time below it
//   Orbit   a small planet with a moon goes round the glass once a minute, the time in the middle
//   Clock   only the time and date, drifting slowly (uses the least power)
//   Off     the screen goes dark
//
// Include after layouts.h and rig.h.

enum IdleScreen { IDLE_DREAM = 0, IDLE_ORBIT, IDLE_CLOCK, IDLE_OFF, IDLE_COUNT };

static inline const char *idleName(int i) {
  static const char *names[IDLE_COUNT] = {"Dream", "Orbit", "Clock", "Off"};
  return (i >= 0 && i < IDLE_COUNT) ? names[i] : names[0];
}
static inline int idleFromName(const char *s) {
  static const char *names[IDLE_COUNT] = {"dream", "orbit", "clock", "off"};
  for (int i = 0; i < IDLE_COUNT; i++) if (s && !strcmp(s, names[i])) return i;
  return -1;
}
static inline int idleStep(int now, int by) { return ((now + by) % IDLE_COUNT + IDLE_COUNT) % IDLE_COUNT; }

struct FaceSpot { float x, y, k; };                // where a face is and how large

static inline FaceSpot mixSpot(const FaceSpot &a, const FaceSpot &b, float u) {
  FaceSpot s = {mix(a.x, b.x, u), mix(a.y, b.y, u), mix(a.k, b.k, u)};
  return s;
}

// Where the face is on a home screen (the same numbers the layouts use)
static inline FaceSpot homeSpot(int layout) {
  const bool tall = !SCREEN_ROUND;
  FaceSpot s = {(float)CX, LCD_HEIGHT / 2.0f, 1.0f};
  if (layout == LAYOUT_CLOCK) { s.y = tall ? 118 : 112; s.k = tall ? 0.42f : 0.36f; }
  if (layout == LAYOUT_STATUS) { s.y = tall ? 74 : 70; s.k = tall ? 0.27f : 0.23f; }
  if (layout == LAYOUT_WORDS) { s.y = tall ? 80 : 78; s.k = tall ? 0.29f : 0.26f; }
  return s;
}

static inline bool insideGlass(int x, int y, int margin) {
  if (y < margin || y >= LCD_HEIGHT - margin) return false;
  return abs(x - CX) <= min(glassWidth(max(0, y - margin)), glassWidth(min(LCD_HEIGHT - 1, y + margin))) / 2 - margin + 10;
}

struct Box { int x0, y0, x1, y1; bool has(int x, int y) const { return x >= x0 && x <= x1 && y >= y0 && y <= y1; } };

// A sky of stars that turns slowly and twinkles, now and then a shooting star. Nothing is drawn inside `keep`.
static void nightSky(float t, float light, const Box &keep) {
  const float far = sqrtf((float)LCD_WIDTH * LCD_WIDTH + (float)LCD_HEIGHT * LCD_HEIGHT) / 2;
  for (int i = 0; i < 120; i++) {
    uint32_t h = scatter(i * 31 + 5);
    float a = (h & 1023) * (TWO_PI_F / 1024) + t * 0.012f, d = far * sqrtf(((h >> 10) & 1023) / 1024.0f);
    int x = CX + (int)(d * cosf(a)), y = LCD_HEIGHT / 2 + (int)(d * sinf(a));
    if (keep.has(x, y) || !insideGlass(x, y, 4)) continue;
    float tw = 0.55f + 0.45f * sinf(t * (0.6f + (h >> 20 & 7) * 0.22f) + (h >> 23));
    uint16_t c = dim565((h >> 28) < 4 ? C_THINK : (h >> 28) < 8 ? C_IDLE : C_WHITE, light * tw);
    gfx->c->fillCircle(x, y, (h >> 26 & 7) == 0 ? 3 : (h >> 26 & 7) < 4 ? 2 : 1, c);
  }
  uint32_t n = (uint32_t)(t / 11.0f), h = scatter(n + 99);
  float u = (t - n * 11.0f - 2.0f) / 0.9f;
  if (u <= 0 || u >= 1.25f) return;
  float sx = CX - LCD_WIDTH * 0.40f + (h % 100) * 0.8f, sy = LCD_HEIGHT * 0.12f + (h >> 8) % 90, side = (h >> 20 & 1) ? 1.0f : -1.0f;
  for (int i = 0; i < 16; i++) {
    float k = u - i * 0.018f;
    if (k < 0 || k > 1) continue;
    int x = CX + (int)(side * (sx + k * 230 - CX)), y = (int)(sy + k * 120);
    if (!keep.has(x, y) && insideGlass(x, y, 4)) gfx->c->fillCircle(x, y, i < 3 ? 2 : 1, dim565(C_WHITE, light * (1 - i / 16.0f)));
  }
}

// The time with the date under it, the middle of the digits at (x, y). `light` 0..1.
static void idleTime(const HomeView &v, int x, int y, int w, int h, int stroke, float light) {
  HomeView still = v;
  still.shift = 0;
  gfx->place(CX, 0, x, y - h / 2, 1.0f, false);
  if (v.timeKnown) {
    clockDigits(still, 0, w, h, stroke, dim565(C_WHITE, 0.8f * light));
    char d[32];
    dateText(d, sizeof(d), v);
    center(d, h + 16, 2, dim565(C_IDLE, 0.85f * light));
  }
  int line = v.timeKnown ? h + 42 : 10;
  char low[24];
  if (v.battery >= 0 && v.battery <= 15 && !v.charging) { snprintf(low, sizeof(low), "Battery %d%%", v.battery); center(low, line, 2, dim565(C_ERROR, light)); }
  else if (!v.paired) center("JazAI is away", line, 2, dim565(C_ERROR, 0.8f * light));
  gfx->reset();
}

// Draws one frame. `since` = seconds since the idle screen began, `from` = where the face was before that.
// Returns where the face is now, so that it can fly back when the device wakes.
static FaceSpot drawIdleScreen(int kind, const HomeView &v, float t, float since, const FaceSpot &from) {
  const bool tall = !SCREEN_ROUND;
  float in = smooth01(since / 1.6f), late = smooth01((since - 0.8f) / 1.4f);      // the face moves first, the rest fades in after it
  FaceSpot at = {(float)CX, LCD_HEIGHT / 2.0f, 0.2f};
  if (kind == IDLE_CLOCK) {                                        // ---------------- Clock
    int dx = (int)((tall ? 34 : 26) * sinf(t * 0.050f)), dy = (int)((tall ? 120 : 62) * sinf(t * 0.031f));
    idleTime(v, CX + dx, LCD_HEIGHT / 2 - 16 + dy, 56, 96, 11, 0.85f * late);
    if (!v.timeKnown) at.k = tall ? 0.34f : 0.32f;                 // no time yet: the face alone
    else at.k = 0.05f;
    if (v.timeKnown && in >= 1) return at;
  } else if (kind == IDLE_ORBIT) {                                 // ---------------- Orbit
    const float rim = 38;
    int dx = (int)(7 * sinf(t * 0.07f)), dy = (int)(7 * cosf(t * 0.053f));
    Box keep = {CX - 142, LCD_HEIGHT / 2 - 130, CX + 142, LCD_HEIGHT / 2 + 112};
    nightSky(t, 0.45f * late, keep);
    float x, y, turn = v.timeKnown ? v.seconds / 60.0f : t / 60.0f;
    for (int i = 0; i < 60; i++) {                                 // a dot for every second; the planet lights the ones behind it
      float gone = turn - i / 60.0f;
      gone -= floorf(gone);
      rimPoint(i / 60.0f, rim, x, y);
      gfx->c->fillCircle((int)x, (int)y, i % 5 ? 2 : 3, dim565(C_IDLE, late * (0.28f + 0.72f * max(0.0f, 1 - gone * 3))));
    }
    rimPoint(turn, rim, x, y);
    gfx->c->fillCircle((int)x, (int)y, 15, C_BLACK);
    gfx->c->fillCircle((int)x, (int)y, 11, dim565(C_AMBER, late));
    gfx->c->fillCircle((int)x - 3, (int)y - 3, 4, dim565(C_WARM, late));
    float m = t * 1.4f;
    gfx->c->fillCircle((int)(x + 22 * cosf(m)), (int)(y + 22 * sinf(m)), 3, dim565(C_WHITE, 0.8f * late));
    at.x = CX + dx; at.y = LCD_HEIGHT / 2 - 78 + dy; at.k = 0.24f;
    if (!v.timeKnown) { at.y += 50; at.k = 0.36f; }
    idleTime(v, CX + dx, LCD_HEIGHT / 2 + 30 + dy, 44, 74, 9, late);
  } else {                                                         // ---------------- Dream
    float bx = (tall ? 46 : 30) * sinf(t * 0.17f), by = (tall ? 58 : 20) * sinf(t * 0.113f + 1);
    int faceUp = tall ? 74 : 66, timeDown = tall ? 74 : 66;
    at.k = tall ? 0.38f : 0.32f;
    if (!v.timeKnown) { faceUp = 10; timeDown = tall ? 110 : 96; at.k = tall ? 0.50f : 0.44f; }
    at.x = CX + bx + 6 * sinf(t * 0.6f); at.y = LCD_HEIGHT / 2 - faceUp + by + 5 * sinf(t * 0.8f);
    int mx = CX + (int)bx, my = LCD_HEIGHT / 2 + (int)by;
    Box keep = {mx - 128, my + timeDown - 48, mx + 128, my + timeDown + 78};
    if (!v.timeKnown && v.paired) keep.x1 = keep.x0 - 1;
    nightSky(t, 0.9f * late, keep);
    idleTime(v, mx, my + timeDown, 42, 70, 9, late);
  }
  FaceSpot now = mixSpot(from, at, in);
  float half = min(222 * now.k, LCD_WIDTH / 2 - 1.0f);             // keep all of it on the glass while it shrinks
  now.x = min(max(now.x, half), LCD_WIDTH - 1 - half);
  now.y = min(max(now.y, half), LCD_HEIGHT - 1 - half);
  gfx->c->fillCircle((int)now.x, (int)now.y, (int)half, C_BLACK);         // no stars behind the face
  if (in < 1 || now.k > 0.1f) {
    gfx->place(CX, FACE_CY, (int)now.x, (int)now.y, now.k, true);
    showFaceNow(LOOK_SLEEPY, t, 0);
    gfx->reset();
  }
  return now;
}
