#pragma once
// The home screens you can swipe between. Each one is drawn from a plain description (HomeView), so they can be drawn
// and looked at on a computer. A small live face sits on every layout and follows what JazAI is doing.
//
//   Face     the big face with the last answer under it
//   Clock    the time, the date, the battery and the Wi-Fi
//   Status   Wi-Fi, JazAI, battery and memory card at a glance
//   Words    the last thing you said and JazAI's answer in large letters
//
// Needs from the sketch: gfx (a PenT), CX, the C_* colours, faces.h, and LCD_WIDTH / LCD_HEIGHT / SCREEN_ROUND.

#include <stdio.h>
#include <string.h>

enum Layout { LAYOUT_FACE = 0, LAYOUT_CLOCK, LAYOUT_STATUS, LAYOUT_WORDS, LAYOUT_COUNT };

static inline const char *layoutName(int i) {
  static const char *names[LAYOUT_COUNT] = {"Face", "Clock", "Status", "Words"};
  return (i >= 0 && i < LAYOUT_COUNT) ? names[i] : "Face";
}

static inline int layoutFromName(const char *s) {
  static const char *names[LAYOUT_COUNT] = {"face", "clock", "status", "words"};
  for (int i = 0; i < LAYOUT_COUNT; i++) if (s && !strcmp(s, names[i])) return i;
  return -1;
}

static inline int layoutStep(int now, int by) { return ((now + by) % LAYOUT_COUNT + LAYOUT_COUNT) % LAYOUT_COUNT; }

struct HomeView {
  bool timeKnown;
  int hour, minute, weekday, day, month;     // weekday 0 = Sunday, month 1 - 12
  float seconds;                             // 0 - 60, with the fraction
  bool clock24;
  int battery;                               // percent, -1 = no battery or not known
  bool charging;
  bool wifi;
  int rssi;
  char ssid[33];
  bool paired;
  bool hasSlot, cardIn;
  uint32_t cardFreeMb;
  const char *heard;                         // the last thing you said
  const char *reply;                         // JazAI's last answer
  const char *note;                          // one line about what is happening now ("" = nothing special)
  uint16_t noteColor;
  int shift;                                 // moves still pictures a little every minute (saves the AMOLED)
  bool dim;
};

// ------------------------------------------------------------------ text helpers (plain, tested)
static inline int wifiBars(bool on, int rssi) {
  if (!on) return 0;
  return rssi >= -60 ? 4 : rssi >= -70 ? 3 : rssi >= -80 ? 2 : 1;
}

static inline int hour12(int h) { int x = h % 12; return x ? x : 12; }

static inline void dateText(char *out, size_t size, const HomeView &v) {
  static const char *days[] = {"Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"};
  static const char *months[] = {"Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"};
  if (!v.timeKnown || v.weekday < 0 || v.weekday > 6 || v.month < 1 || v.month > 12) { snprintf(out, size, "%s", ""); return; }
  if (v.clock24) snprintf(out, size, "%s, %s %d", days[v.weekday], months[v.month - 1], v.day);
  else snprintf(out, size, "%s, %s %d  %s", days[v.weekday], months[v.month - 1], v.day, v.hour < 12 ? "AM" : "PM");
}

static inline void sizeText(char *out, size_t size, uint32_t mb) {
  if (mb >= 1024) snprintf(out, size, "%u.%u GB free", (unsigned)(mb / 1024), (unsigned)((mb % 1024) * 10 / 1024));
  else snprintf(out, size, "%u MB free", (unsigned)mb);
}

#define WORDS_MAX 24
// Breaks text into lines of at most `width` characters at spaces; long words are cut. Returns the number of lines.
// When it does not all fit, the last line ends in "...".
static inline int wrapWords(const char *text, int width, char lines[][WORDS_MAX + 1], int maxLines) {
  if (width > WORDS_MAX) width = WORDS_MAX;
  if (width < 4) width = 4;
  int n = 0;
  const char *p = text ? text : "";
  while (*p == ' ') p++;
  while (*p && n < maxLines) {
    int len = (int)strlen(p), cut = len <= width ? len : width;
    if (len > width) {
      int s = width;
      while (s > 0 && p[s] != ' ') s--;
      if (s > 0) cut = s;
    }
    memcpy(lines[n], p, cut);
    lines[n][cut] = 0;
    while (cut > 0 && lines[n][cut - 1] == ' ') lines[n][--cut] = 0;
    p += len <= width ? len : (cut > 0 ? cut : width);
    while (*p == ' ') p++;
    n++;
  }
  if (*p && n > 0) {
    int len = (int)strlen(lines[n - 1]);
    if (len > width - 3) len = width - 3;
    strcpy(lines[n - 1] + len, "...");
  }
  return n;
}

// How wide something may be at height y and stay on the glass.
static inline int glassWidth(int y) {
#if SCREEN_ROUND
  float r = LCD_WIDTH / 2.0f, d = y - LCD_HEIGHT / 2.0f, q = r * r - d * d;
  return q > 0 ? (int)(2.0f * sqrtf(q)) - 28 : 0;
#else
  int edge = y < LCD_HEIGHT / 2 ? y : LCD_HEIGHT - 1 - y;        // the watch glass has round corners of about 80 pixels
  if (edge >= 80) return LCD_WIDTH - 28;
  float d = 80.0f - edge, q = 80.0f * 80.0f - d * d;
  return LCD_WIDTH - 28 - 2 * (int)(80.0f - (q > 0 ? sqrtf(q) : 0));
#endif
}

// ------------------------------------------------------------------ shapes
static inline void digit(int x, int y, int w, int h, int t, int n, uint16_t color) {        // n < 0 draws a dash
  static const uint8_t segs[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F};
  uint8_t s = (n >= 0 && n <= 9) ? segs[n] : 0x40;
  int half = h / 2, g = 2, len = w - t - 2 * g, tall = half - t / 2 - 2 * g - t / 2;
  if (s & 0x01) gfx->fillRoundRect(x + t / 2 + g, y, len, t, t / 2, color);
  if (s & 0x40) gfx->fillRoundRect(x + t / 2 + g, y + half - t / 2, len, t, t / 2, color);
  if (s & 0x08) gfx->fillRoundRect(x + t / 2 + g, y + h - t, len, t, t / 2, color);
  if (s & 0x20) gfx->fillRoundRect(x, y + t / 2 + g, t, tall, t / 2, color);
  if (s & 0x02) gfx->fillRoundRect(x + w - t, y + t / 2 + g, t, tall, t / 2, color);
  if (s & 0x10) gfx->fillRoundRect(x, y + half + g, t, tall, t / 2, color);
  if (s & 0x04) gfx->fillRoundRect(x + w - t, y + half + g, t, tall, t / 2, color);
}

static inline void clockDigits(const HomeView &v, int y, int w, int h, int t, uint16_t color) {
  const int gap = 12, colon = 34;
  int hh = v.clock24 ? v.hour : hour12(v.hour);
  bool lead = !v.timeKnown || v.clock24 || hh >= 10;
  bool one = v.timeKnown && hh / 10 == 1;                  // a leading 1 is only as wide as its stroke, so the time stays centred
  int first = one ? t : w;
  int total = (lead ? first + gap : 0) + 3 * w + gap + colon;
  int x = CX - total / 2 + v.shift;
  if (lead) { digit(x - (w - first), y, w, h, t, v.timeKnown ? hh / 10 : -1, color); x += first + gap; }
  digit(x, y, w, h, t, v.timeKnown ? hh % 10 : -1, color); x += w;
  gfx->fillCircle(x + colon / 2, y + h / 3, t / 2 + 1, color);
  gfx->fillCircle(x + colon / 2, y + h * 2 / 3, t / 2 + 1, color);
  x += colon;
  digit(x, y, w, h, t, v.timeKnown ? v.minute / 10 : -1, color); x += w + gap;
  digit(x, y, w, h, t, v.timeKnown ? v.minute % 10 : -1, color);
}

static inline uint16_t batteryColor(int percent, bool charging) {
  return charging ? C_LISTEN : percent <= 15 ? C_ERROR : percent <= 35 ? C_THINK : C_IDLE;
}

static inline void batteryIcon(int x, int y, int percent, bool charging) {                  // 44 x 20
  gfx->fillRoundRect(x, y, 40, 20, 5, C_DIM);
  gfx->fillRoundRect(x + 2, y + 2, 36, 16, 4, C_BLACK);
  gfx->fillRect(x + 41, y + 6, 3, 8, C_DIM);
  if (percent >= 0) {
    int w = 32 * percent / 100;
    if (w > 0) gfx->fillRect(x + 4, y + 4, w, 12, batteryColor(percent, charging));
  }
  if (charging) { gfx->fillTriangle(x + 22, y + 2, x + 13, y + 11, x + 21, y + 11, C_WHITE); gfx->fillTriangle(x + 18, y + 18, x + 27, y + 9, x + 19, y + 9, C_WHITE); }
}

static inline void wifiIcon(int x, int y, int bars) {                                        // 34 x 20
  for (int i = 0; i < 4; i++) {
    int h = 5 + i * 5;
    gfx->fillRect(x + i * 9, y + 20 - h, 6, h, i < bars ? C_IDLE : RGB565(45, 52, 60));
  }
}

static inline void textLeft(const char *s, int x, int y, int size, uint16_t color) {
  gfx->setTextSize(size); gfx->setTextColor(color); gfx->setCursor(x, y); gfx->print(s);
}
static inline void textRight(const char *s, int x, int y, int size, uint16_t color) { textLeft(s, x - (int)strlen(s) * 6 * size, y, size, color); }

static inline void dots(int current, int y) {                                                // which layout you are on
  for (int i = 0; i < LAYOUT_COUNT; i++)
    gfx->fillCircle(CX - (LAYOUT_COUNT - 1) * 9 + i * 18, y, i == current ? 4 : 2, i == current ? C_WHITE : C_DIM);
}

// The battery and Wi-Fi signs side by side, centred on x
static inline void signs(const HomeView &v, int x, int y) {
  int w = 34 + (v.battery >= 0 ? 24 + 44 + 8 + 48 : 0), left = x - w / 2;
  wifiIcon(left, y, wifiBars(v.wifi, v.rssi));
  if (v.battery < 0) return;
  char t[16];
  snprintf(t, sizeof(t), "%d%%", v.battery);
  batteryIcon(left + 58, y, v.battery, v.charging);
  textLeft(t, left + 58 + 52, y + 3, 2, C_DIM);
}

static inline void noteLine(const HomeView &v, int y) {
  if (!v.note || !v.note[0]) return;
  char l[1][WORDS_MAX + 1];
  int w = glassWidth(y + 8) / 12;
  if (wrapWords(v.note, w, l, 1)) center(l[0], y, 2, v.noteColor);
}

// ------------------------------------------------------------------ the layouts
// `miniFace(x, y, size)` draws the live face with its middle at (x, y).
typedef void (*MiniFace)(int x, int y, float size);

static const int DOTS_Y = LCD_HEIGHT - 62;

static inline void layoutClock(const HomeView &v, MiniFace face) {
  bool tall = !SCREEN_ROUND;
  uint16_t ink = v.dim ? dim565(C_WHITE, 0.55f) : C_WHITE;
  face(CX + v.shift, tall ? 118 : 112, tall ? 0.42f : 0.36f);
  int y = tall ? 226 : 206, h = tall ? 116 : 104;
  clockDigits(v, y + v.shift, 66, h, 13, ink);
  char t[32];
  dateText(t, sizeof(t), v);
  if (t[0]) center(t, y + h + 20, tall ? 3 : 2, C_IDLE);
  else center("Waiting for the time", y + h + 20, 2, C_DIM);
  if (v.note && v.note[0]) noteLine(v, y + h + (tall ? 56 : 46));
  else signs(v, CX, y + h + (tall ? 58 : 46));
}

static inline void statusCard(int y, int h, const char *label, const char *value, uint16_t light, int bar) {
  int w = min(glassWidth(y), glassWidth(y + h));
  if (w > 370) w = 370;
  int x = CX - w / 2;
  gfx->fillRoundRect(x, y, w, h, 14, RGB565(24, 32, 40));
  gfx->fillCircle(x + 20, y + h / 2, 6, light);
  char l[1][WORDS_MAX + 1];
  int room = (w - 38 - 14) / 12 - (int)strlen(label) - 1;
  textLeft(label, x + 38, y + h / 2 - 8, 2, C_WHITE);
  if (room >= 4 && wrapWords(value, room, l, 1)) textRight(l[0], x + w - 14, y + h / 2 - 8, 2, C_DIM);
  if (bar >= 0) {
    gfx->fillRect(x + 38, y + h - 8, w - 60, 3, RGB565(45, 52, 60));
    if (bar > 0) gfx->fillRect(x + 38, y + h - 8, (w - 60) * min(bar, 100) / 100, 3, light);
  }
}

static inline void layoutStatus(const HomeView &v, MiniFace face) {
  bool tall = !SCREEN_ROUND;
  face(CX, tall ? 74 : 70, tall ? 0.27f : 0.23f);
  int rows = v.hasSlot ? 4 : 3, h = tall ? 62 : 58, step = h + 8;
  int y = tall ? 138 : 128;
  char t[40];
  if (v.timeKnown) {
    snprintf(t, sizeof(t), v.clock24 ? "%02d:%02d" : "%d:%02d %s", v.clock24 ? v.hour : hour12(v.hour), v.minute, v.hour < 12 ? "AM" : "PM");
    if (rows == 3) { center(t, y + rows * step + 6, 3, C_WHITE); }
  }
  statusCard(y, h, "Wi-Fi", v.wifi ? v.ssid : "not joined", v.wifi ? C_LISTEN : C_ERROR, v.wifi ? wifiBars(true, v.rssi) * 25 : -1);
  statusCard(y + step, h, "JazAI", v.paired ? "ready" : "not connected", v.paired ? C_LISTEN : C_ERROR, -1);
  char b[24];
  if (v.battery >= 0) snprintf(b, sizeof(b), "%d%%%s", v.battery, v.charging ? " charging" : "");
  else snprintf(b, sizeof(b), "%s", "none");
  statusCard(y + 2 * step, h, "Battery", b, v.battery >= 0 ? batteryColor(v.battery, v.charging) : C_DIM, v.battery);
  if (v.hasSlot) {
    char s[24];
    if (v.cardIn) sizeText(s, sizeof(s), v.cardFreeMb);
    else snprintf(s, sizeof(s), "%s", "no card");
    statusCard(y + 3 * step, h, "Card", s, v.cardIn ? C_LISTEN : C_DIM, -1);
  }
}

static inline void layoutWords(const HomeView &v, MiniFace face) {
  bool tall = !SCREEN_ROUND;
  face(CX, tall ? 80 : 78, tall ? 0.29f : 0.26f);
  char l[7][WORDS_MAX + 1];
  int y = tall ? 154 : 146;
  if (v.note && v.note[0]) { noteLine(v, y); y += 28; }
  else if (v.heard && v.heard[0]) {
    int n = wrapWords(v.heard, min(24, glassWidth(y) / 12), l, 2);
    for (int i = 0; i < n; i++) { center(l[i], y, 2, C_DIM); y += 22; }
    y += 8;
  }
  if (!v.reply || !v.reply[0]) { center("Press BOOT and talk", y + 40, 2, C_DIM); return; }
  int bottom = DOTS_Y - 14, space = (bottom - y) / 31;
  if (space > 7) space = 7;
  int narrow = min(glassWidth(y), glassWidth(bottom - 8));
  int n = wrapWords(v.reply, narrow / 18, l, space);
  for (int i = 0; i < n; i++) center(l[i], y + i * 31, 3, C_WHITE);
}
