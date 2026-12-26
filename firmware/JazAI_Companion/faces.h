#pragma once
// Shapes that every face uses, and the two faces that are pictures of their own. Everything is drawn from plain shapes
// (circles, rounded boxes, lines, triangles), so there are no picture files, and everything is a function of time, so it moves.
//
//   offline                                 the board has lost the PC
//   reminder                                a JazAI reminder is due (a ringing bell and the reminder text)
//
// The face that waits, listens, thinks, speaks, smiles and sleeps is in rig.h.
//
// They are written for a 466 x 466 square with its middle at (CX, FACE_CY). The pen (pen.h) moves and shrinks them.
//
// Needs from the sketch:  gfx (a PenT, see pen.h);  const int CX;  C_BLACK C_WHITE C_DIM C_IDLE C_LISTEN C_THINK
//                         C_SPEAK C_ERROR C_WARM C_AMBER C_CHEEK

#include <math.h>
#include <string.h>

static const int FACE_CY = 233;            // the middle of a face
static const float LOOP_S = 4.8f;          // the animations repeat every 4.8 seconds
static const float TWO_PI_F = 6.2831853f;

static inline float wave(float t, float n, float phase = 0.0f) { return sinf(TWO_PI_F * (t / LOOP_S * n + phase)); }

// 1 = eyes open, dips to nearly 0 and back during a blink that starts at `at` seconds and lasts `dur`
static inline float blinkOpen(float t, float at, float dur = 0.22f) {
  float u = fmodf(t - at, LOOP_S);
  if (u < 0) u += LOOP_S;
  if (u > dur) return 1.0f;
  return 0.08f + 0.92f * fabsf(u - dur / 2) / (dur / 2);
}

// a colour made darker: k = 1 unchanged, 0 black (RGB565)
static inline uint16_t dim565(uint16_t c, float k) {
  if (k < 0) k = 0;
  if (k > 1) k = 1;
  uint16_t r = (uint16_t)(((c >> 11) & 31) * k), g = (uint16_t)(((c >> 5) & 63) * k), b = (uint16_t)((c & 31) * k);
  return (r << 11) | (g << 5) | b;
}

static inline bool active(uint32_t until, uint32_t now) { return until != 0 && (int32_t)(until - now) > 0; }

// ------------------------------------------------------------------ small shapes
static void center(const char *s, int y, int size, uint16_t color) {
  int16_t x1, y1; uint16_t w, h;
  gfx->setTextSize(size);
  gfx->getTextBounds(s, 0, 0, &x1, &y1, &w, &h);
  gfx->setCursor(CX - (int)w / 2, y);
  gfx->setTextColor(color);
  gfx->print(s);
}

static void frown(int cx, int cy, int halfWidth, int depth, int thick, uint16_t color) {
  for (int x = -halfWidth; x <= halfWidth; x++) {
    float u = (float)x / halfWidth;
    gfx->fillCircle(cx + x, cy - (int)(depth * (1.0f - u * u)), thick, color);   // ends low, middle high
  }
}

// part of a circle drawn as a thick line. Angles in degrees: 0 = right, 90 = up.
static void arcDots(int cx, int cy, int r, float a0, float a1, int thick, uint16_t color) {
  float span = fabsf(a1 - a0) * 0.0174533f;
  int n = (int)(span * r / 2.0f);
  if (n < 8) n = 8;
  for (int i = 0; i <= n; i++) {
    float a = (a0 + (a1 - a0) * i / n) * 0.0174533f;
    gfx->fillCircle(cx + (int)(r * cosf(a)), cy - (int)(r * sinf(a)), thick, color);
  }
}

static void thickLine(int x0, int y0, int x1, int y1, int radius, uint16_t color) {
  int steps = max(abs(x1 - x0), abs(y1 - y0));
  if (steps < 1) steps = 1;
  for (int i = 0; i <= steps; i++) gfx->fillCircle(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps, radius, color);
}

static void ring(uint16_t color, float extra) {
  int r = 214 + (int)(extra * 10);
#if !SCREEN_ROUND
  if (!gfx->mini) {                                  // the watch glass is a rounded rectangle: the ring follows its edge
    int in = 12 - (int)(extra * 10);
    for (int k = 0; k < 4; k++) gfx->c->drawRoundRect(in + k, in + k, LCD_WIDTH - 2 * (in + k), LCD_HEIGHT - 2 * (in + k), 76 - k, color);
    return;
  }
#endif
  int lines = gfx->mini ? 9 : 4;
  if (gfx->mini) r = min(r, (int)((LCD_WIDTH / 2 - 4) / gfx->k));      // a large round face still fits the narrower watch
  for (int k = 0; k < lines; k++) gfx->drawCircle(CX, FACE_CY, r - k, color);
}

static void sparkle(int x, int y, int r, uint16_t color) {   // four-point star
  int q = max(1, r / 4);
  gfx->fillTriangle(x, y - r, x - q, y, x + q, y, color);
  gfx->fillTriangle(x, y + r, x - q, y, x + q, y, color);
  gfx->fillTriangle(x - r, y, x, y - q, x, y + q, color);
  gfx->fillTriangle(x + r, y, x, y - q, x, y + q, color);
}

// text of up to two lines of 24 characters, broken at a space
static void captionLines(const char *text, int y1, int y2, uint16_t color) {
  char a[26], b[26];
  size_t n = strlen(text);
  size_t cut = n <= 24 ? n : 24;
  if (n > 24) { while (cut > 12 && text[cut] != ' ') cut--; }
  strlcpy(a, text, min(cut + 1, sizeof(a)));
  const char *rest = text + cut;
  while (*rest == ' ') rest++;
  const size_t most = SCREEN_ROUND ? 21 : 24;                      // the round glass is narrower down there
  strlcpy(b, rest, most + 1);
  if (strlen(rest) > most) strcpy(b + most - 3, "...");
  center(a, y1, 2, color);
  if (b[0]) center(b, y2, 2, color);
}

// ------------------------------------------------------------------ offline: the PC cannot be reached
static void faceOffline(float t, const char *status) {
  ring(dim565(C_ERROR, 0.65f + 0.35f * wave(t, 2)), 0);
  int look = (int)(10 * wave(t, 1)), dip = (int)(3 * wave(t, 2));
  int hh = max(6, (int)(52 * blinkOpen(t, 3.4f)));
  for (int side = -1; side <= 1; side += 2) {                      // tired eyes that drift and blink
    int ox = CX + side * 82 + look;
    gfx->fillRoundRect(ox - 26, 214 + dip - hh / 2, 52, hh, min(26, hh / 2), C_WHITE);
    if (hh > 40) gfx->fillTriangle(ox - 30, 180 + dip, ox + 30, 180 + dip, ox + (side == -1 ? -30 : 30), 214 + dip, C_BLACK);   // drooping lids
  }
  frown(CX, 326, 46, 18 + (int)(3 * wave(t, 2, 0.25f)), 4, C_ERROR);
  int stage = (int)(t / LOOP_S * 6) % 4;                           // the Wi-Fi symbol "searches": each arc lights in turn
  gfx->fillCircle(CX, 128, 5, C_DIM);
  static const int radii[3] = {22, 40, 58};
  for (int i = 0; i < 3; i++) arcDots(CX, 128, radii[i], 45, 135, 3, stage > i ? C_DIM : dim565(C_DIM, 0.25f));
  thickLine(CX - 40, 86, CX + 40, 146, 2, C_ERROR);                // slash through it
  center("Can't reach JazAI", 366, 2, C_ERROR);
  if (status && status[0]) center(status, 392, 2, C_DIM);
}

// ------------------------------------------------------------------ reminder: a bell that rings
// The bell outline is calculated, not stored: half the width at each row of a smooth profile.
static const int BELL_KNOB_TOP = 96, BELL_KNOB_W = 51, BELL_KNOB_H = 39;
static const int BELL_TOP = 125, BELL_H = 164, BELL_HW = 86;
static const int CLAP_TOP = 293, CLAP_H = 20, CLAP_HW = 29;
static const int WAVE_CY = 198;

static float bellProfile(float v) {                                // 0 = top of the bell, 1 = lower edge
  if (v < 0.40f) return 0.79f * powf(1.0f - powf(1.0f - v / 0.40f, 2.4f), 1.0f / 2.4f);
  if (v < 0.70f) return 0.79f + 0.05f * (v - 0.40f) / 0.30f;
  if (v < 0.92f) return 0.84f + 0.16f * sinf(1.5707963f * (v - 0.70f) / 0.22f);
  float e = (v - 0.92f) / 0.08f;
  return 1.0f - 0.14f * e * e;                                     // rounded lower corner
}

static void faceReminder(float t, const char *text) {
  float u = fmodf(t, 1.2f);                                        // a ring lasts 1.2 s, then it repeats
  int sw = (int)(20 * expf(-2.2f * u) * sinf(TWO_PI_F * 4.0f * u));
  ring(dim565(C_WARM, 0.7f + 0.3f * expf(-3 * u)), 0);
  const int span = BELL_TOP + BELL_H - BELL_KNOB_TOP;              // the whole bell swings from the top: lower rows move more
  gfx->fillRoundRect(CX - BELL_KNOB_W / 2 + sw * 15 / span, BELL_KNOB_TOP, BELL_KNOB_W, BELL_KNOB_H, 10, C_WARM);   // the loop on top
  for (int y = 0; y < BELL_H; y++) {
    int hw = (int)(BELL_HW * bellProfile((y + 0.5f) / BELL_H) + 0.5f);
    int row = BELL_TOP + y;
    int off = sw * (row - BELL_KNOB_TOP) / span;
    gfx->fillRect(CX + off - hw, row, 2 * hw + 1, 1, C_WARM);
  }
  int clapOff = sw * (CLAP_TOP - BELL_KNOB_TOP) / span + (int)(sw * 0.1f);   // the clapper lags a little behind
  for (int r = 0; r < CLAP_H; r++) {
    float v = (float)r / CLAP_H;
    int hw = (int)(CLAP_HW * sqrtf(1.0f - v * v) + 0.5f);
    gfx->fillRect(CX + clapOff - hw, CLAP_TOP + r, 2 * hw + 1, 1, C_AMBER);
  }
  if (u < 0.8f) {                                                  // sound marks slide out and fade, then rest until the next ring
    float k = min(1.0f, u / 0.5f);
    int out = (int)(10 * k);
    uint16_t c = dim565(C_WARM, 1.0f - 0.6f * k);
    arcDots(CX + 71 + out / 2, WAVE_CY, 27, -65, 65, 4, c);        // right, inner
    arcDots(CX - 71 - out / 2, WAVE_CY, 27, 115, 245, 4, c);       // left, inner
    arcDots(CX + 74 + out, WAVE_CY, 46, -78, 78, 4, c);            // right, outer
    arcDots(CX - 74 - out, WAVE_CY, 46, 102, 258, 4, c);           // left, outer
  }
  center("Reminder", 320, 3, C_WHITE);
  if (text && text[0]) captionLines(text, 354, 374, C_DIM);
}
