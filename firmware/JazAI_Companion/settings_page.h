#pragma once
// The settings page: a scrollable list, a gear icon for the face screens, and the touch
// hit-testing. The list is rebuilt from a plain description of the board (DeviceView), and the page only ever
// returns an action; the sketch does the work. Everything here is drawn from simple shapes.
//
// Needs from the sketch:  Arduino_Canvas *gfx;  const int CX;  C_BLACK C_WHITE C_DIM C_IDLE C_LISTEN C_THINK
//                         C_ERROR  and  center()  (from faces.h)

#include <stdio.h>
#include <string.h>
#include <math.h>
#include "netplan.h"

#define PAGE_MAX_ROWS 48

#ifndef LCD_WIDTH                 // on a computer (tests) the round screen is assumed
#define LCD_WIDTH 466
#define LCD_HEIGHT 466
#define SCREEN_ROUND 1
#endif

enum RowKind { ROW_HEADER = 0, ROW_INFO, ROW_ITEM, ROW_STEPPER, ROW_BUTTON };

// What a tap on a row means. A stepper's "up" is its "down" action + 1.
enum PageAction {
  ACT_NONE = 0, ACT_BACK, ACT_AUTO, ACT_USE_NET, ACT_PORT_DOWN, ACT_PORT_UP, ACT_CHECK, ACT_USE_BEST,
  ACT_VOL_DOWN, ACT_VOL_UP, ACT_PHONE_SETUP, ACT_FORGET, ACT_RESTART,
  ACT_LAYOUT_PREV, ACT_LAYOUT_NEXT, ACT_CLOCK_KIND, ACT_CARD,
  ACT_IDLE_PREV, ACT_IDLE_NEXT, ACT_IDLE_SHOW,
  ACT_BRIGHT_DOWN, ACT_BRIGHT_UP, ACT_SAVER_PREV, ACT_SAVER_NEXT
};

struct PageRow {
  uint8_t kind;
  uint8_t action;
  int8_t arg;
  bool selected;
  bool danger;
  char label[32];
  char value[40];
};

struct PageHit { uint8_t action; int8_t arg; };

// Everything the page needs to know, filled in by the sketch.
struct DeviceView {
  char status[48];
  bool paired;
  char ssid[33];
  int rssi;                       // dBm of the network now joined (0 = none)
  char host[64];
  uint16_t port;
  bool tls;
  bool autoMode;
  int current;                    // index of the network in use
  const NetProfile *nets;
  int nNets;
  int volume;                     // 0 - 100
  bool checking;
  bool checkRan;
  ApResult results[MAX_NETS];
  int nResults;
  int best;                       // index into results, -1 when none usable
  bool forgetArmed;
  char mac[20];
  bool touchOk;
  int touchX, touchY;
  char layout[12];                // the home screen in use ("" = this row is left out)
  char idle[12];                  // the idle screen in use
  int brightness;                 // percent, 10 - 100
  char saver[12];                 // battery saver: Auto, Always or Off
  bool clock24;
  int battery;                    // percent, -1 = none
  bool charging;
  bool hasSlot, cardIn;
  char card[24];                  // "28.9 GB free"
};

// ------------------------------------------------------------------ geometry
static const int PG_TOP = 76;
#define PG_BOTTOM (LCD_HEIGHT - 74)          // the scrolling area
#define TRACK_X (SCREEN_ROUND ? 420 : LCD_WIDTH - 18)
static const int BACK_W = 150, BACK_H = 44;
#define BACK_X (LCD_WIDTH / 2 - 75)
#define BACK_Y (LCD_HEIGHT - 68)
static const int GEAR_HIT = 34;
#define GEAR_X (LCD_WIDTH / 2)
#define GEAR_Y (LCD_HEIGHT - 36)

static inline int rowHeight(const PageRow &r) {
  if (r.kind == ROW_HEADER) return 34;
  if (r.kind == ROW_STEPPER) return 70;
  return r.value[0] ? 58 : 46;
}

static inline int pageContentHeight(const PageRow *rows, int n) {
  int h = 0;
  for (int i = 0; i < n; i++) h += rowHeight(rows[i]) + 6;
  return h;
}

static inline float pageMaxScroll(const PageRow *rows, int n) {
  float m = (float)(pageContentHeight(rows, n) - (PG_BOTTOM - PG_TOP));
  return m > 0 ? m : 0;
}

static inline float pageClamp(float scroll, const PageRow *rows, int n) {
  float m = pageMaxScroll(rows, n);
  if (scroll < 0) return 0;
  if (scroll > m) return m;
  return scroll;
}

// How wide a row may be at height y so it stays inside the circle.
static inline int chordWidth(int y) {
  if (!SCREEN_ROUND)
  return LCD_WIDTH - 66;                                // the watch: straight sides (the corners are outside the list)
  float dy = (float)y - 233.0f;
  float h2 = 233.0f * 233.0f - dy * dy;
  int w = h2 > 0 ? (int)(2.0f * sqrtf(h2)) - 28 : 0;
  return w > 344 ? 344 : w;
}

static inline void fitText(char *out, size_t size, const char *in, int maxChars) {
  if (maxChars < 3) maxChars = 3;
  if ((int)size <= maxChars) maxChars = (int)size - 1;
  size_t n = strlen(in);
  if ((int)n <= maxChars) { memcpy(out, in, n + 1); return; }
  memcpy(out, in, maxChars - 2);
  out[maxChars - 2] = '.'; out[maxChars - 1] = '.'; out[maxChars] = 0;
}

// ------------------------------------------------------------------ building the list
static inline PageRow *addRow(PageRow *rows, int &n, uint8_t kind, const char *label, const char *value = "",
                              uint8_t action = ACT_NONE, int8_t arg = 0, bool selected = false, bool danger = false) {
  if (n >= PAGE_MAX_ROWS) return &rows[PAGE_MAX_ROWS - 1];
  PageRow &r = rows[n++];
  memset(&r, 0, sizeof(r));
  r.kind = kind; r.action = action; r.arg = arg; r.selected = selected; r.danger = danger;
  strncpy(r.label, label, sizeof(r.label) - 1);
  strncpy(r.value, value, sizeof(r.value) - 1);
  return &r;
}

static inline int buildRows(const DeviceView &v, PageRow *rows) {
  int n = 0;
  char t[140];
  addRow(rows, n, ROW_HEADER, "Connection");
  addRow(rows, n, ROW_INFO, v.status[0] ? v.status : "Starting", v.paired ? "paired with JazAI" : "");
  if (v.ssid[0]) { snprintf(t, sizeof(t), "%s, %s", v.ssid, signalWord(v.rssi)); addRow(rows, n, ROW_INFO, "Wi-Fi", t); }
  else addRow(rows, n, ROW_INFO, "Wi-Fi", "not joined");
  snprintf(t, sizeof(t), "%s:%u%s", v.host[0] ? v.host : "none", (unsigned)v.port, v.tls ? " secure" : "");
  addRow(rows, n, ROW_INFO, "JazAI PC", t);

  if (v.layout[0]) {
    addRow(rows, n, ROW_HEADER, "Screen");
    snprintf(t, sizeof(t), "%d%%", v.brightness);
    addRow(rows, n, ROW_STEPPER, "Brightness", t, ACT_BRIGHT_DOWN);
    addRow(rows, n, ROW_STEPPER, "Battery saver", v.saver, ACT_SAVER_PREV);
    addRow(rows, n, ROW_STEPPER, "Home screen", v.layout, ACT_LAYOUT_PREV);
    addRow(rows, n, ROW_STEPPER, "Idle screen", v.idle, ACT_IDLE_PREV);
    addRow(rows, n, ROW_BUTTON, "Show idle screen", "touch to come back", ACT_IDLE_SHOW);
    addRow(rows, n, ROW_BUTTON, "Clock", v.clock24 ? "24 hour" : "12 hour (AM / PM)", ACT_CLOCK_KIND);
  }

  addRow(rows, n, ROW_HEADER, "Connect using");
  addRow(rows, n, ROW_ITEM, "Automatic", "tries each saved network", ACT_AUTO, 0, v.autoMode);
  for (int i = 0; i < v.nNets; i++) {
    if (!v.nets[i].used) continue;
    addRow(rows, n, ROW_ITEM, kindName(v.nets[i].kind), v.nets[i].ssid, ACT_USE_NET, (int8_t)i, !v.autoMode && v.current == i);
  }
  for (int i = 0; i < v.nNets; i++) {
    if (v.nets[i].used && v.nets[i].kind == NET_BOARD) {
      addRow(rows, n, ROW_INFO, "Join your PC to", v.nets[i].ssid);
      addRow(rows, n, ROW_INFO, "Password", v.nets[i].pass[0] ? v.nets[i].pass : "(open)");
      break;
    }
  }

  addRow(rows, n, ROW_HEADER, "Port");
  snprintf(t, sizeof(t), "%u", (unsigned)v.port);
  addRow(rows, n, ROW_STEPPER, "JazAI port", t, ACT_PORT_DOWN);

  addRow(rows, n, ROW_HEADER, "Best connection");
  addRow(rows, n, ROW_BUTTON, "Check access point",
         v.checking ? "checking, please wait..." : (v.checkRan ? "run it again" : "tests every saved network"), ACT_CHECK);
  if (v.checkRan) {
    for (int i = 0; i < v.nResults; i++) {
      const ApResult &r = v.results[i];
      int p = r.profile;
      const NetProfile &np = v.nets[p];
      char name[40];
      snprintf(name, sizeof(name), "%s", np.ssid);
      if (r.score >= 0) snprintf(t, sizeof(t), "%d points, %s, %d ms", r.score, signalWord(r.rssi), r.answerMs);
      else snprintf(t, sizeof(t), "%s", whyNot(r));
      addRow(rows, n, ROW_INFO, name, t, ACT_NONE, 0, i == v.best);
    }
    if (v.best >= 0) {
      char label[48];
      snprintf(label, sizeof(label), "Use best: %s", v.nets[v.results[v.best].profile].ssid);
      addRow(rows, n, ROW_BUTTON, label, "", ACT_USE_BEST);
    }
  }

  addRow(rows, n, ROW_HEADER, "Sound");
  snprintf(t, sizeof(t), "%d", v.volume);
  addRow(rows, n, ROW_STEPPER, "Volume", t, ACT_VOL_DOWN);

  addRow(rows, n, ROW_HEADER, "Set up");
  addRow(rows, n, ROW_BUTTON, "Edit networks on phone", "opens a setup page", ACT_PHONE_SETUP);
  addRow(rows, n, ROW_BUTTON, "Forget JazAI pairing", v.forgetArmed ? "tap again to confirm" : "pair again with a new code", ACT_FORGET, 0, false, true);
  addRow(rows, n, ROW_BUTTON, "Restart board", "", ACT_RESTART);

  addRow(rows, n, ROW_HEADER, "About");
  addRow(rows, n, ROW_INFO, "Board", v.mac);
  if (v.battery >= 0) { snprintf(t, sizeof(t), "%d%%%s", v.battery, v.charging ? ", charging" : ""); addRow(rows, n, ROW_INFO, "Battery", t); }
  if (v.hasSlot) addRow(rows, n, ROW_BUTTON, "Memory card", v.cardIn ? v.card : "none, tap to look again", ACT_CARD);
  if (v.touchOk) { snprintf(t, sizeof(t), "last tap %d, %d", v.touchX, v.touchY); addRow(rows, n, ROW_INFO, "Touch", t); }
  else addRow(rows, n, ROW_INFO, "Touch", "not found");
  return n;
}

// ------------------------------------------------------------------ drawing
static inline void gearIcon(int cx, int cy, int r, uint16_t color) {
  for (int i = 0; i < 8; i++) {
    float a = i * 0.7853982f;
    gfx->fillCircle(cx + (int)(cosf(a) * (r - 2)), cy + (int)(sinf(a) * (r - 2)), r / 4 + 1, color);
  }
  gfx->fillCircle(cx, cy, r - 3, color);
  gfx->fillCircle(cx, cy, r / 3 + 1, C_BLACK);
}

static inline void textAt(const char *s, int y, int size, uint16_t color) { center(s, y, size, color); }

// `pressed` is the row being touched (or -1); it is drawn lighter.
static inline void drawSettings(const PageRow *rows, int n, float scroll, int pressed) {
  gfx->fillScreen(C_BLACK);
  textAt("Settings", 30, 3, C_WHITE);
  int y = PG_TOP - (int)scroll;
  const uint16_t FILL = RGB565(24, 32, 40), FILL_ON = RGB565(40, 70, 80), FILL_PRESS = RGB565(60, 90, 100), EDGE = RGB565(60, 74, 86);
  for (int i = 0; i < n; i++) {
    const PageRow &r = rows[i];
    int h = rowHeight(r);
    int top = y, bottom = y + h;
    y += h + 6;
    if (bottom < PG_TOP || top > PG_BOTTOM) continue;
    int mid = (top + bottom) / 2;
    int w = chordWidth(mid < PG_TOP ? PG_TOP : (mid > PG_BOTTOM ? PG_BOTTOM : mid));
    int x = CX - w / 2;
    int chars = (w - 24) / 12;
    char t[48];
    if (r.kind == ROW_HEADER) {
      fitText(t, sizeof(t), r.label, chars);
      textAt(t, top + 10, 2, C_IDLE);
      continue;
    }
    uint16_t body = (i == pressed) ? FILL_PRESS : (r.selected ? FILL_ON : FILL);
    gfx->fillRoundRect(x, top, w, h, 14, EDGE);
    gfx->fillRoundRect(x + 2, top + 2, w - 4, h - 4, 12, body);
    uint16_t labelColor = r.danger ? C_ERROR : C_WHITE;
    if (r.selected && r.kind == ROW_ITEM) gfx->fillCircle(x + 16, mid, 6, C_LISTEN);
    if (r.selected && r.kind == ROW_INFO) gfx->fillCircle(x + 16, mid, 6, C_LISTEN);
    if (r.kind == ROW_STEPPER) {
      fitText(t, sizeof(t), r.label, chars);
      textAt(t, top + 8, 2, C_DIM);
      int by = top + 34;
      gfx->fillRoundRect(x + 18, by, 62, 30, 10, EDGE);
      gfx->fillRect(x + 38, by + 13, 22, 4, C_WHITE);                                       // minus
      gfx->fillRoundRect(x + w - 80, by, 62, 30, 10, EDGE);
      gfx->fillRect(x + w - 60, by + 13, 22, 4, C_WHITE);                                   // plus
      gfx->fillRect(x + w - 51, by + 4, 4, 22, C_WHITE);
      fitText(t, sizeof(t), r.value, 8);
      textAt(t, by + 7, 2, C_THINK);
      continue;
    }
    fitText(t, sizeof(t), r.label, chars - (r.selected ? 2 : 0));
    if (r.value[0]) {
      textAt(t, top + 9, 2, labelColor);
      char u[48];
      fitText(u, sizeof(u), r.value, chars);
      textAt(u, top + 32, 2, r.kind == ROW_BUTTON ? C_IDLE : C_DIM);
    } else {
      textAt(t, mid - 8, 2, labelColor);
    }
  }
  // a thin bar shows where you are in a long page
  float maxScroll = pageMaxScroll(rows, n);
  if (maxScroll > 0) {
    int trackTop = PG_TOP + 20, trackH = (PG_BOTTOM - PG_TOP) - 40;
    int thumbH = trackH * (PG_BOTTOM - PG_TOP) / (pageContentHeight(rows, n) > 0 ? pageContentHeight(rows, n) : 1);
    if (thumbH < 24) thumbH = 24;
    int thumbY = trackTop + (int)((trackH - thumbH) * (scroll / maxScroll));
    gfx->fillRect(TRACK_X, trackTop, 3, trackH, RGB565(40, 48, 56));
    gfx->fillRect(TRACK_X, thumbY, 3, thumbH, C_DIM);
  }
  // a black band hides rows that scrolled under the title and the Back button
  gfx->fillRect(0, 0, LCD_WIDTH, PG_TOP - 8, C_BLACK);
  textAt("Settings", 30, 3, C_WHITE);
  gfx->fillRect(0, PG_BOTTOM + 4, LCD_WIDTH, LCD_HEIGHT - PG_BOTTOM - 4, C_BLACK);
  gfx->fillRoundRect(BACK_X, BACK_Y, BACK_W, BACK_H, 18, RGB565(60, 74, 86));
  gfx->fillRoundRect(BACK_X + 2, BACK_Y + 2, BACK_W - 4, BACK_H - 4, 16, RGB565(24, 32, 40));
  textAt("Back", BACK_Y + 14, 2, C_WHITE);
}

// ------------------------------------------------------------------ touch
// Which row (if any) is at screen position (x, y)?
static inline int rowAt(const PageRow *rows, int n, float scroll, int x, int y) {
  (void)x;
  if (y < PG_TOP || y > PG_BOTTOM) return -1;
  int top = PG_TOP - (int)scroll;
  for (int i = 0; i < n; i++) {
    int h = rowHeight(rows[i]);
    if (y >= top && y < top + h) return rows[i].kind == ROW_HEADER ? -1 : i;
    top += h + 6;
  }
  return -1;
}

static inline PageHit hitSettings(const PageRow *rows, int n, float scroll, int x, int y) {
  PageHit none = {ACT_NONE, 0};
  if (x >= BACK_X && x < BACK_X + BACK_W && y >= BACK_Y && y < BACK_Y + BACK_H) { PageHit h = {ACT_BACK, 0}; return h; }
  int i = rowAt(rows, n, scroll, x, y);
  if (i < 0) return none;
  const PageRow &r = rows[i];
  if (r.kind == ROW_STEPPER) {
    PageHit h = {ACT_NONE, 0};
    if (x < CX - 60) h.action = r.action;                       // minus (left part of the row)
    else if (x > CX + 60) h.action = r.action + 1;              // plus (right part)
    return h;
  }
  if (r.kind == ROW_ITEM || r.kind == ROW_BUTTON) { PageHit h = {r.action, r.arg}; return h; }
  return none;
}

static inline bool gearHit(int x, int y) {
  int dx = x - GEAR_X, dy = y - GEAR_Y;
  return dx * dx + dy * dy <= GEAR_HIT * GEAR_HIT;
}
