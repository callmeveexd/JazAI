#pragma once
// Touch. The 1.75C has a CST9217, read with the SensorLib library that Waveshare ships with the board. The watch has
// either an FT3168/FT6146 (0x38) or a CST820 (0x15) depending on when it was made; both report the finger in the same
// five bytes, so one small reader handles them (touchDecode, tested on a computer).
//
// Needs from the sketch:  Wire already started, pin_config.h, config.h

#include "gesture.h"
#include "touch_decode.h"
#include "TouchDrvCSTXXX.hpp"
TouchDrvCST92xx touchDev;

bool touchOk = false;
const char *touchName = "none";
uint8_t touchAddr = 0;
volatile bool touchIrq = false;
bool touchHeld = false;                 // a finger is on the glass right now
int touchX = 0, touchY = 0;             // the last place a finger was seen
uint32_t touchSeenAt = 0;
Gesture gesture;

void IRAM_ATTR onTouchIrq() { touchIrq = true; }

static void touchInitCst9217() {
  pinMode(TP_RST, OUTPUT);
  digitalWrite(TP_RST, LOW); delay(30);
  digitalWrite(TP_RST, HIGH); delay(50);
  touchDev.setPins(TP_RST, TP_INT);
  touchOk = touchDev.begin(Wire, 0x5A, IIC_SDA, IIC_SCL);
  if (!touchOk) { Serial.println("touch controller not found"); return; }
  touchDev.sleep();
  touchDev.reset();
  touchDev.setMaxCoordinates(LCD_WIDTH, LCD_HEIGHT);
  touchDev.setMirrorXY(TOUCH_MIRROR_X, TOUCH_MIRROR_Y);
  pinMode(TP_INT, INPUT_PULLUP);
  attachInterrupt(TP_INT, onTouchIrq, FALLING);
  touchName = "CST9217"; touchAddr = 0x5A;
  Serial.println("touch ready");
}

static bool touchReadCst9217(int &px, int &py) {
  int16_t x[1] = {0}, y[1] = {0};
  if (touchDev.getPoint(x, y, 1) <= 0) return false;
  px = x[0]; py = y[0];
  return true;
}
static bool touchAnswers(uint8_t addr) { Wire.beginTransmission(addr); return Wire.endTransmission() == 0; }
static void touchWrite(uint8_t reg, uint8_t value) { Wire.beginTransmission(touchAddr); Wire.write(reg); Wire.write(value); Wire.endTransmission(); }

static void touchInitFt() {
  pinMode(TP_RST, OUTPUT);
  digitalWrite(TP_RST, LOW); delay(20);
  digitalWrite(TP_RST, HIGH); delay(120);          // a sleeping CST820 only answers shortly after a reset
  if (touchAnswers(0x15)) { touchAddr = 0x15; touchName = "CST820"; touchWrite(0xFE, 1); }     // 0xFE = 1: do not fall asleep
  else if (touchAnswers(0x38)) { touchAddr = 0x38; touchName = "FT3168"; }
  touchOk = touchAddr != 0;
  if (!touchOk) { Serial.println("touch controller not found"); return; }
  pinMode(TP_INT, INPUT_PULLUP);
  attachInterrupt(TP_INT, onTouchIrq, FALLING);
  Serial.printf("touch ready (%s)\n", touchName);
}

static bool touchReadFt(int &px, int &py) {
  uint8_t b[5];
  Wire.beginTransmission(touchAddr);
  Wire.write(0x02);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(touchAddr, (uint8_t)5) != 5) return false;
  for (int i = 0; i < 5; i++) b[i] = Wire.read();
  return touchDecode(b, LCD_WIDTH, LCD_HEIGHT, px, py);
}
void touchInit() { if (TOUCH_CST9217) touchInitCst9217(); else touchInitFt(); }
static bool touchRead(int &px, int &py) { return TOUCH_CST9217 ? touchReadCst9217(px, py) : touchReadFt(px, py); }

// Call every pass of loop(). Returns what the finger just did (nothing most of the time).
GestureEvent touchPoll(uint32_t now) {
  static uint32_t lastRead = 0;
  GestureEvent none = {G_NONE, 0, 0, 0};
  if (!touchOk) return none;
  if (touchIrq || (touchHeld && now - lastRead >= 16)) {
    touchIrq = false;
    lastRead = now;
    int x = 0, y = 0;
    if (touchRead(x, y)) { touchHeld = true; touchSeenAt = now; touchX = x; touchY = y; }
  }
  if (touchHeld && now - touchSeenAt > 90) touchHeld = false;     // no report for a moment: the finger has lifted
  return gesture.update(touchHeld, touchX, touchY, now);
}
