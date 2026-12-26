#pragma once
// The micro SD card (only on boards that have a slot: HAS_SD). Used for a small event log and shown on the Status
// layout and the settings page. The log holds things like "paired" or "cannot reach the PC" with the time. It never
// holds what you say, JazAI's answers, passwords or the pairing code. A card is never formatted by this firmware.
//
// Cards up to 32 GB (FAT32) work; bigger cards must be formatted as FAT32 first.

struct SdInfo { bool present; uint32_t totalMb; uint32_t freeMb; };
SdInfo sdInfo = {false, 0, 0};

#if HAS_SD
#include <FS.h>
#include <SD_MMC.h>
#define SD_LOG "/jazai/events.log"
#define SD_LOG_OLD "/jazai/events.old.log"
#define SD_LOG_MAX (512UL * 1024UL)

static void sdMeasure() {
  sdInfo.totalMb = (uint32_t)(SD_MMC.totalBytes() / (1024ULL * 1024ULL));
  sdInfo.freeMb = (uint32_t)((SD_MMC.totalBytes() - SD_MMC.usedBytes()) / (1024ULL * 1024ULL));
}

// Looks for a card. Also used again when the settings page or the DevTool asks, so a card can be put in later.
bool sdMount() {
  sdInfo = {false, 0, 0};
  SD_MMC.end();
  pinMode(SD_CS_IO, INPUT_PULLUP);
  if (!SD_MMC.setPins(SD_CLK_IO, SD_CMD_IO, SD_D0_IO)) return false;
  if (!SD_MMC.begin("/sdcard", true /* one data line */, false /* never format */)) { SD_MMC.end(); Serial.println("no micro SD card"); return false; }
  if (SD_MMC.cardType() == CARD_NONE) { SD_MMC.end(); return false; }
  sdInfo.present = true;
  sdMeasure();
  if (!SD_MMC.exists("/jazai")) SD_MMC.mkdir("/jazai");
  Serial.printf("micro SD card: %u MB, %u MB free\n", (unsigned)sdInfo.totalMb, (unsigned)sdInfo.freeMb);
  return true;
}

void sdLog(const char *ev, const char *text) {
  if (!sdInfo.present || !strcmp(ev, "pair")) return;             // the pairing code is never written down
  File f = SD_MMC.open(SD_LOG, FILE_APPEND);
  if (!f) { sdInfo.present = false; return; }                      // the card was taken out
  char stamp[24];
  time_t t = time(nullptr);
  if (t > 1700000000) { struct tm tmv; gmtime_r(&t, &tmv); strftime(stamp, sizeof(stamp), "%Y-%m-%d %H:%M:%SZ", &tmv); }
  else snprintf(stamp, sizeof(stamp), "+%lus", (unsigned long)(millis() / 1000));
  f.printf("%s %s %s\n", stamp, ev, text ? text : "");
  size_t size = f.size();
  f.close();
  if (size > SD_LOG_MAX) { SD_MMC.remove(SD_LOG_OLD); SD_MMC.rename(SD_LOG, SD_LOG_OLD); }
}

// Writes a small file, reads it back and removes it. Returns nullptr when fine, otherwise what went wrong.
const char *sdSelfTest() {
  static const char *path = "/jazai/selftest.tmp";
  uint8_t out[512], in[512];
  for (size_t i = 0; i < sizeof(out); i++) out[i] = (uint8_t)(i * 37 + 11);
  File f = SD_MMC.open(path, FILE_WRITE);
  if (!f) return "could not create a file (is the card locked or full?)";
  size_t w = f.write(out, sizeof(out));
  f.close();
  if (w != sizeof(out)) { SD_MMC.remove(path); return "could not write to the card"; }
  f = SD_MMC.open(path, FILE_READ);
  if (!f) return "could not open the test file again";
  size_t r = f.read(in, sizeof(in));
  f.close();
  SD_MMC.remove(path);
  if (r != sizeof(in) || memcmp(in, out, sizeof(in))) return "the card gave back different data";
  return nullptr;
}
#else
bool sdMount() { return false; }
void sdLog(const char *, const char *) {}
const char *sdSelfTest() { return "this board has no card slot"; }
#endif
