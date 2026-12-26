#pragma once
// Battery level from the AXP2101 power chip (both boards have one, at 0x34). Only reads; never changes a power rail.
// Also the battery saver: planFor() is the one place that says how much to save and when.
// powerDecode() and planFor() are plain C++ and tested on a computer. Include config.h first.
#include <stdint.h>
#include <string.h>

#define AXP_ADDR 0x34
#define AXP_STATUS1 0x00
#define AXP_STATUS2 0x01
#define AXP_PERCENT 0xA4

struct PowerInfo {
  bool ok;            // the power chip answered
  bool battery;       // a battery is connected
  bool charging;
  bool usb;           // running from the cable
  int percent;        // 0 - 100, or -1 when not known
};

static inline PowerInfo powerDecode(int status1, int status2, int percent) {
  PowerInfo p = {false, false, false, false, -1};
  if (status1 < 0 || status2 < 0) return p;
  p.ok = true;
  p.battery = status1 & 0x08;
  p.usb = (status1 & 0x20) && !(status2 & 0x08);
  p.charging = p.battery && ((status2 >> 5) & 0x03) == 1;
  if (p.battery && percent >= 0 && percent <= 100) p.percent = percent;
  return p;
}

// ------------------------------------------------------------------ battery saver
enum Saver { SAVER_AUTO = 0, SAVER_ON, SAVER_OFF, SAVER_COUNT };

static inline const char *saverName(int i) {
  static const char *names[SAVER_COUNT] = {"Auto", "Always", "Off"};
  return (i >= 0 && i < SAVER_COUNT) ? names[i] : names[0];
}
static inline int saverFromName(const char *s) {
  static const char *names[SAVER_COUNT] = {"auto", "always", "off"};
  for (int i = 0; i < SAVER_COUNT; i++) if (s && !strcmp(s, names[i])) return i;
  return -1;
}
static inline int saverStep(int now, int by) { return ((now + by) % SAVER_COUNT + SAVER_COUNT) % SAVER_COUNT; }

static inline bool onBattery(const PowerInfo &p) { return p.ok && p.battery && !p.usb; }
static inline bool savingNow(int saver, const PowerInfo &p) { return saver == SAVER_ON || (saver == SAVER_AUTO && onBattery(p)); }

// Brightness in percent to the value the panel wants (0 - 255). The idle screen gets a fifth.
static inline int brightnessLevel(int percent, bool idle) {
  if (percent < 10) percent = 10;
  if (percent > 100) percent = 100;
  int level = percent * 255 / 100;
  if (!idle) return level;
  return level / 5 < 8 ? 8 : level / 5;
}

enum Doing { DOING_WORK = 0, DOING_NOTHING, DOING_IDLE_SCREEN, DOING_DARK };   // work = listening, thinking, speaking, settings, a finger on the glass

struct PowerPlan {
  uint32_t idleAfter;     // the idle screen comes this long after the last thing that happened
  uint32_t darkAfter;     // and the screen goes dark this long after it (0 = never)
  uint32_t frameGap;      // time between two pictures
  uint32_t retryGap;      // time between two tries to reach the PC
  uint32_t joinGap;       // time between two tries to join the Wi-Fi
  int cpuMhz;             // never below 80: the Wi-Fi needs that
  bool radioNaps;         // the Wi-Fi sleeps between beacons (answers come a fraction of a second later)
  uint32_t nap;           // the processor rests this long in every round of the main loop
};

static inline PowerPlan planFor(bool saving, bool battery, Doing doing, bool stillScreen) {
  PowerPlan p;
  p.idleAfter = saving ? SAVER_DIM_MS : IDLE_DIM_MS;
  p.darkAfter = saving ? SAVER_OFF_MS : battery ? BATTERY_OFF_MS : 0;
  p.frameGap = 45; p.retryGap = 3000; p.joinGap = 15000;
  p.cpuMhz = 240; p.radioNaps = false; p.nap = 0;
  if (doing == DOING_WORK) return p;                               // full speed whenever you use it
  p.nap = 3;
  p.radioNaps = saving;
  if (doing == DOING_NOTHING) { if (saving) { p.frameGap = 66; p.cpuMhz = 160; } return p; }
  p.frameGap = stillScreen ? 500 : saving ? 125 : 80;
  if (saving) { p.cpuMhz = 80; p.retryGap = 10000; }
  if (doing == DOING_DARK) {
    p.nap = 12;
    if (saving) { p.retryGap = 30000; p.joinGap = 60000; }
  }
  return p;
}

#ifdef ARDUINO
static int axpRead(uint8_t reg) {
  Wire.beginTransmission(AXP_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom((uint8_t)AXP_ADDR, (uint8_t)1) != 1) return -1;
  return Wire.read();
}

PowerInfo power = {false, false, false, false, -1};

void powerTick(uint32_t now) {
  static uint32_t last = 0;
  if (last && now - last < (power.ok ? 10000u : 300000u)) return;     // no answer: asking again costs time, so wait longer
  last = now ? now : 1;
  power = powerDecode(axpRead(AXP_STATUS1), axpRead(AXP_STATUS2), axpRead(AXP_PERCENT));
}
#endif
