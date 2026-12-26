#pragma once
// All drawing goes through this small wrapper. It can shift and shrink whatever is drawn, so the same face code draws
// a full-screen face on the round board, a full-screen face on the watch, and a small face beside the clock.
// Plain C++: `Canvas` is Arduino_Canvas on the board and a stand-in on a computer (tests/firmware).
#include <stdint.h>

template <class Canvas>
struct PenT {
  Canvas *c;
  float k = 1.0f;                 // size: 1 = as written
  int ax = 0, ay = 0;             // the point in the drawing ...
  int px = 0, py = 0;             // ... that lands on this point of the screen
  bool mini = false;              // a small face: words are left out
  explicit PenT(Canvas *canvas) : c(canvas) {}

  void reset() { k = 1.0f; ax = ay = px = py = 0; mini = false; }
  void place(int fromX, int fromY, int toX, int toY, float size, bool small) { ax = fromX; ay = fromY; px = toX; py = toY; k = size; mini = small; }
  int X(int x) const { return px + (int)floorf((x - ax) * k + 0.5f); }
  int Y(int y) const { return py + (int)floorf((y - ay) * k + 0.5f); }
  int L(int v) const { int n = (int)floorf(v * k + 0.5f); return v > 0 && n < 1 ? 1 : n; }

  void fillScreen(uint16_t col) { c->fillScreen(col); }
  void fillCircle(int x, int y, int r, uint16_t col) { c->fillCircle(X(x), Y(y), L(r), col); }
  void drawCircle(int x, int y, int r, uint16_t col) { c->drawCircle(X(x), Y(y), L(r), col); }
  void fillEllipse(int x, int y, int rx, int ry, uint16_t col) { c->fillEllipse(X(x), Y(y), L(rx), L(ry), col); }
  void fillRect(int x, int y, int w, int h, uint16_t col) {      // edges are placed separately, so rows of a shape never leave gaps
    int x0 = X(x), y0 = Y(y), x1 = X(x + w), y1 = Y(y + h);
    c->fillRect(x0, y0, x1 > x0 ? x1 - x0 : 1, y1 > y0 ? y1 - y0 : 1, col);
  }
  void fillRoundRect(int x, int y, int w, int h, int r, uint16_t col) {
    int ww = L(w), hh = L(h), rr = L(r), m = (ww < hh ? ww : hh) / 2;
    c->fillRoundRect(X(x), Y(y), ww, hh, rr > m ? m : rr, col);
  }
  void drawRoundRect(int x, int y, int w, int h, int r, uint16_t col) { c->drawRoundRect(X(x), Y(y), L(w), L(h), L(r), col); }
  void fillTriangle(int x0, int y0, int x1, int y1, int x2, int y2, uint16_t col) { c->fillTriangle(X(x0), Y(y0), X(x1), Y(y1), X(x2), Y(y2), col); }

  void setTextSize(int s) { c->setTextSize(s); }
  void setTextColor(uint16_t col) { c->setTextColor(col); }
  void setTextWrap(bool on) { c->setTextWrap(on); }
  void setCursor(int x, int y) { c->setCursor(X(x), Y(y)); }
  void getTextBounds(const char *s, int x, int y, int16_t *x1, int16_t *y1, uint16_t *w, uint16_t *h) { c->getTextBounds(s, x, y, x1, y1, w, h); }
  void print(const char *s) { if (!mini) c->print(s); }
};
