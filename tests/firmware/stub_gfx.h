// A tiny stand-in for Arduino_GFX so the page code can be compiled and run on a computer. Drawing calls are
// recorded as lines of text so a test (or a preview script) can see what would be drawn.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#define RGB565(r,g,b) ((uint16_t)((((r)&0xF8)<<8)|(((g)&0xFC)<<3)|((b)>>3)))
struct Arduino_Canvas {
  int ts = 1, cx = 0, cy = 0; uint16_t tc = 0;
  std::vector<std::string> ops;
  std::vector<std::string> texts;
  void rec(const char *kind, int a, int b, int c, int d, int e, int f = 0) { char buf[96]; snprintf(buf, sizeof(buf), "%s %d %d %d %d %d %d", kind, a, b, c, d, e, f); ops.push_back(buf); }
  void fillScreen(uint16_t c) { ops.clear(); texts.clear(); rec("screen", c, 0, 0, 0, 0); }
  void fillRect(int x, int y, int w, int h, uint16_t c) { rec("rect", x, y, w, h, c); }
  void fillRoundRect(int x, int y, int w, int h, int r, uint16_t c) { rec("rrect", x, y, w, h, r, c); }
  void fillCircle(int x, int y, int r, uint16_t c) { rec("circle", x, y, r, c, 0); }
  void setTextSize(int s) { ts = s; } void setTextColor(uint16_t c) { tc = c; } void setCursor(int x, int y) { cx = x; cy = y; } void setTextWrap(bool) {}
  void getTextBounds(const char *s, int, int, int16_t *x1, int16_t *y1, uint16_t *w, uint16_t *h) { *x1 = 0; *y1 = 0; *w = (uint16_t)(strlen(s) * 6 * ts); *h = (uint16_t)(8 * ts); }
  void print(const char *s) { char buf[200]; snprintf(buf, sizeof(buf), "text %d %d %d %d %s", cx, cy, ts, tc, s); ops.push_back(buf); texts.push_back(s); }
};
static Arduino_Canvas *gfx = new Arduino_Canvas();
static const int CX = 233;
#define C_BLACK RGB565(0, 0, 0)
#define C_WHITE RGB565(235, 240, 245)
#define C_DIM   RGB565(110, 120, 130)
#define C_IDLE  RGB565(70, 190, 200)
#define C_LISTEN RGB565(90, 220, 120)
#define C_THINK RGB565(255, 190, 60)
#define C_SPEAK RGB565(230, 110, 200)
#define C_ERROR RGB565(255, 90, 90)
static void center(const char *s, int y, int size, uint16_t color) {
  int16_t x1, y1; uint16_t w, h;
  gfx->setTextSize(size); gfx->getTextBounds(s, 0, 0, &x1, &y1, &w, &h);
  gfx->setCursor(CX - (int)w / 2, y); gfx->setTextColor(color); gfx->print(s);
}
