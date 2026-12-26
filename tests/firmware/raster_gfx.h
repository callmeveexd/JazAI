// A stand-in for Arduino_Canvas that really draws, so the faces and layouts can be checked (and looked at) on a
// computer. Text is drawn with the 5x7 font when FONT_HEADER is given, otherwise as solid blocks.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#ifdef FONT_HEADER
#define PROGMEM
#include FONT_HEADER
#endif
using std::max;
using std::min;
#define RGB565(r, g, b) ((uint16_t)((((r)&0xF8) << 8) | (((g)&0xFC) << 3) | ((b) >> 3)))
#if defined(__GLIBC__) && (__GLIBC__ < 2 || (__GLIBC__ == 2 && __GLIBC_MINOR__ < 38)) || defined(_WIN32)
static inline size_t strlcpy(char *d, const char *s, size_t n) { size_t l = strlen(s); if (n) { size_t c = l < n - 1 ? l : n - 1; memcpy(d, s, c); d[c] = 0; } return l; }
#endif

struct TextBox { int x, y, w, h; std::string s; };

struct Raster {
  int W, H;
  std::vector<uint16_t> px;
  std::vector<TextBox> texts;
  long outside = 0;                 // pixels drawn off the panel
  int ts = 1, cx = 0, cy = 0;
  uint16_t tc = 0;
  Raster(int w, int h) : W(w), H(h), px(w * h, 0) {}
  void dot(int x, int y, uint16_t c) { if (x < 0 || y < 0 || x >= W || y >= H) { outside++; return; } px[y * W + x] = c; }
  void fillScreen(uint16_t c) { std::fill(px.begin(), px.end(), c); texts.clear(); outside = 0; }
  void fillRect(int x, int y, int w, int h, uint16_t c) { for (int j = 0; j < h; j++) for (int i = 0; i < w; i++) dot(x + i, y + j, c); }
  void fillEllipse(int x, int y, int rx, int ry, uint16_t c) {
    for (int j = -ry; j <= ry; j++) for (int i = -rx; i <= rx; i++) if ((double)i * i / max(1, rx * rx) + (double)j * j / max(1, ry * ry) <= 1.0) dot(x + i, y + j, c);
  }
  void fillCircle(int x, int y, int r, uint16_t c) { fillEllipse(x, y, r, r, c); }
  void drawCircle(int x, int y, int r, uint16_t c) { for (int a = 0; a < 3600; a++) dot(x + (int)lround(r * cos(a * M_PI / 1800)), y + (int)lround(r * sin(a * M_PI / 1800)), c); }
  bool inRR(int i, int j, int w, int h, int r) {
    int dx = i < r ? r - i : (i >= w - r ? i - (w - r - 1) : 0), dy = j < r ? r - j : (j >= h - r ? j - (h - r - 1) : 0);
    return dx * dx + dy * dy <= r * r || !dx || !dy;
  }
  void fillRoundRect(int x, int y, int w, int h, int r, uint16_t c) { for (int j = 0; j < h; j++) for (int i = 0; i < w; i++) if (inRR(i, j, w, h, r)) dot(x + i, y + j, c); }
  void drawRoundRect(int x, int y, int w, int h, int r, uint16_t c) {
    for (int j = 0; j < h; j++) for (int i = 0; i < w; i++)
      if (inRR(i, j, w, h, r) && !(i > 0 && j > 0 && i < w - 1 && j < h - 1 && inRR(i - 1, j - 1, w - 2, h - 2, r - 1))) dot(x + i, y + j, c);
  }
  void fillTriangle(int x0, int y0, int x1, int y1, int x2, int y2, uint16_t c) {
    for (int y = min(y0, min(y1, y2)); y <= max(y0, max(y1, y2)); y++) for (int x = min(x0, min(x1, x2)); x <= max(x0, max(x1, x2)); x++) {
      long a = (long)(x1 - x0) * (y - y0) - (long)(y1 - y0) * (x - x0), b = (long)(x2 - x1) * (y - y1) - (long)(y2 - y1) * (x - x1), d = (long)(x0 - x2) * (y - y2) - (long)(y0 - y2) * (x - x2);
      if ((a >= 0 && b >= 0 && d >= 0) || (a <= 0 && b <= 0 && d <= 0)) dot(x, y, c);
    }
  }
  void setTextSize(int s) { ts = s; }
  void setTextColor(uint16_t c) { tc = c; }
  void setCursor(int x, int y) { cx = x; cy = y; }
  void setTextWrap(bool) {}
  void getTextBounds(const char *s, int, int, int16_t *x1, int16_t *y1, uint16_t *w, uint16_t *h) { *x1 = *y1 = 0; *w = (uint16_t)(strlen(s) * 6 * ts); *h = (uint16_t)(8 * ts); }
  void print(const char *s) {
    texts.push_back({cx, cy, (int)strlen(s) * 6 * ts, 8 * ts, s});
    for (; *s; s++, cx += 6 * ts) for (int col = 0; col < 5; col++) {
#ifdef FONT_HEADER
      unsigned char bits = font[(unsigned char)*s * 5 + col];
#else
      unsigned char bits = *s == ' ' ? 0 : 0x7F;
#endif
      for (int row = 0; row < 8; row++) if (bits >> row & 1) fillRect(cx + col * ts, cy + row * ts, ts, ts, tc);
    }
  }
  void save(const char *path) {
    FILE *f = fopen(path, "wb");
    if (!f) return;
    fprintf(f, "P6 %d %d 255\n", W, H);
    for (uint16_t p : px) { unsigned char c[3] = {(unsigned char)((p >> 11) << 3), (unsigned char)(((p >> 5) & 63) << 2), (unsigned char)((p & 31) << 3)}; fwrite(c, 1, 3, f); }
    fclose(f);
  }
};
