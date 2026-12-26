// Draws every face and every home screen for one board and checks that nothing leaves the glass; also tests the text
// helpers, the touch reader and the battery decoder.
//   g++ -std=c++17 -Wall -Wextra -DJAZAI_BOARD=206 -I../../firmware/JazAI_Companion layouts_test.cpp && ./a.out [folder for pictures]
#include "raster_gfx.h"
#include "pin_config.h"
#include "pen.h"
#include "config.h"
#include "power.h"
#include "touch_decode.h"

static Raster raster(LCD_WIDTH, LCD_HEIGHT);
static PenT<Raster> pen(&raster);
static PenT<Raster> *gfx = &pen;
static const int CX = LCD_WIDTH / 2;
#define C_BLACK RGB565(0, 0, 0)
#define C_WHITE RGB565(235, 240, 245)
#define C_DIM   RGB565(110, 120, 130)
#define C_IDLE  RGB565(70, 190, 200)
#define C_LISTEN RGB565(90, 220, 120)
#define C_THINK RGB565(255, 190, 60)
#define C_SPEAK RGB565(230, 110, 200)
#define C_ERROR RGB565(255, 90, 90)
#define C_WARM RGB565(255, 200, 90)
#define C_AMBER RGB565(255, 150, 60)
#define C_CHEEK RGB565(240, 120, 140)
#include "faces.h"
#include "rig.h"
#include "layouts.h"
#include "idle.h"
#include "settings_page.h"

static int failures = 0, frames = 0;
static const char *folder = nullptr;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)

static float faceTime = 1.7f;
static int faceKind = 0;
static float drowsy = 0;
static void drawKind() { showFaceNow((Look)faceKind, faceTime, 0.6f, drowsy); }
static void settle() { rig.at = -1; }              // put the face straight into its pose
static void mini(int x, int y, float size) { pen.place(CX, FACE_CY, x, y, size, true); drawKind(); pen.reset(); }

static bool onGlass(int x, int y) {
  if (x < 0 || y < 0 || x >= LCD_WIDTH || y >= LCD_HEIGHT) return false;
#if SCREEN_ROUND
  float dx = x - LCD_WIDTH / 2.0f, dy = y - LCD_HEIGHT / 2.0f;
  return dx * dx + dy * dy <= (LCD_WIDTH / 2.0f) * (LCD_WIDTH / 2.0f);
#else
  int ex = min(x, LCD_WIDTH - 1 - x), ey = min(y, LCD_HEIGHT - 1 - y);
  if (ex >= 80 || ey >= 80) return true;
  return (80 - ex) * (80 - ex) + (80 - ey) * (80 - ey) <= 80 * 80;
#endif
}

static void done(const char *name) {
  frames++;
  if (raster.outside) { printf("FAIL %s: %ld pixels off the panel\n", name, raster.outside); failures++; }
  for (const TextBox &t : raster.texts)
    if (!onGlass(t.x, t.y) || !onGlass(t.x + t.w - 1, t.y) || !onGlass(t.x, t.y + t.h - 1) || !onGlass(t.x + t.w - 1, t.y + t.h - 1)) {
      printf("FAIL %s: text \"%s\" at %d,%d (%d wide) is off the glass\n", name, t.s.c_str(), t.x, t.y, t.w); failures++;
    }
  for (size_t i = 0; i < raster.texts.size(); i++) for (size_t j = i + 1; j < raster.texts.size(); j++) {
    const TextBox &a = raster.texts[i], &b = raster.texts[j];
    if (a.s == b.s && a.x == b.x && a.y == b.y) continue;          // the settings title is drawn twice on purpose
    if ((a.s == "z" || a.s == "Z") && (b.s == "z" || b.s == "Z")) continue;       // the sleepy Z's rise through each other
    if (a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h) { printf("FAIL %s: \"%s\" and \"%s\" overlap\n", name, a.s.c_str(), b.s.c_str()); failures++; }
  }
  long lost = 0;                                                   // lit pixels in the corners that the glass covers
  for (int y = 0; y < LCD_HEIGHT; y++) for (int x = 0; x < LCD_WIDTH; x++) if (raster.px[y * LCD_WIDTH + x] && !onGlass(x, y)) lost++;
  if (lost && strncmp(name, "settings", 8)) { printf("FAIL %s: %ld lit pixels under the frame\n", name, lost); failures++; }
  if (folder) { char p[300]; snprintf(p, sizeof(p), "%s/%d-%s.ppm", folder, JAZAI_BOARD, name); raster.save(p); }
}

static HomeView view() {
  HomeView v;
  memset(&v, 0, sizeof(v));
  v.timeKnown = true; v.hour = 22; v.minute = 48; v.weekday = 6; v.day = 26; v.month = 12;
  v.battery = 76; v.wifi = true; v.rssi = -58; strcpy(v.ssid, "HomeNet-2G-Upstairs"); v.paired = true;
  v.hasSlot = HAS_SD; v.cardIn = true; v.cardFreeMb = 29600;
  v.heard = "what is on my calendar tomorrow"; v.reply = "You have two events tomorrow: Dentist at 9:30 AM and lunch with Sam at noon. The rest of the day is free, so it is a good day for the garden.";
  v.note = "";
  return v;
}
static const char *slugs[] = {"face", "clock", "status", "words"};
static void home(int layout, const HomeView &v, const char *tag) {
  raster.fillScreen(0);
  if (layout == LAYOUT_CLOCK) layoutClock(v, mini);
  else if (layout == LAYOUT_STATUS) layoutStatus(v, mini);
  else layoutWords(v, mini);
  dots(layout, DOTS_Y);
  gearIcon(GEAR_X, GEAR_Y, 14, C_DIM);
  char name[64];
  snprintf(name, sizeof(name), "%s-%s", slugs[layout], tag);
  done(name);
}

int main(int argc, char **argv) {
  if (argc > 1) folder = argv[1];

  // text helpers
  char l[7][WORDS_MAX + 1];
  CHECK(wrapWords("", 20, l, 5) == 0 && wrapWords(nullptr, 20, l, 5) == 0 && wrapWords("   ", 20, l, 5) == 0);
  CHECK(wrapWords("hello there", 20, l, 5) == 1 && !strcmp(l[0], "hello there"));
  CHECK(wrapWords("one two three four", 9, l, 5) == 3 && !strcmp(l[0], "one two") && !strcmp(l[1], "three") && !strcmp(l[2], "four"));
  CHECK(wrapWords("supercalifragilistic", 8, l, 5) == 3 && !strcmp(l[0], "supercal"));
  CHECK(wrapWords("a b c d e f g h i j k l m n", 6, l, 2) == 2 && !strcmp(l[1] + strlen(l[1]) - 3, "..."));
  for (int w = -3; w < 40; w++) for (int m = 1; m < 7; m++) { int n = wrapWords("The quick brown fox   jumps over extraordinarily lazy dogs, twice a day, every day.", w, l, m); CHECK(n <= m); for (int i = 0; i < n; i++) CHECK((int)strlen(l[i]) <= max(4, min(w, WORDS_MAX))); }
  CHECK(hour12(0) == 12 && hour12(12) == 12 && hour12(13) == 1 && hour12(23) == 11);
  CHECK(wifiBars(false, -30) == 0 && wifiBars(true, -50) == 4 && wifiBars(true, -90) == 1);
  char t[40];
  HomeView v = view();
  dateText(t, sizeof(t), v); CHECK(!strcmp(t, "Sat, Dec 26  PM"));
  v.clock24 = true; dateText(t, sizeof(t), v); CHECK(!strcmp(t, "Sat, Dec 26"));
  v.month = 13; dateText(t, sizeof(t), v); CHECK(!t[0]);
  sizeText(t, sizeof(t), 29600); CHECK(!strcmp(t, "28.9 GB free"));
  sizeText(t, sizeof(t), 1023); CHECK(!strcmp(t, "1023 MB free"));
  CHECK(layoutStep(0, -1) == LAYOUT_WORDS && layoutStep(LAYOUT_WORDS, 1) == 0 && layoutFromName("clock") == LAYOUT_CLOCK && layoutFromName("x") == -1 && layoutFromName(nullptr) == -1);

  // battery
  PowerInfo p = powerDecode(-1, 0, 50); CHECK(!p.ok && p.percent == -1);
  p = powerDecode(0x28, 0x20, 64); CHECK(p.ok && p.battery && p.usb && p.charging && p.percent == 64);
  p = powerDecode(0x08, 0x48, 64); CHECK(p.battery && !p.usb && !p.charging && p.percent == 64);
  p = powerDecode(0x20, 0x00, 0); CHECK(!p.battery && p.usb && p.percent == -1);
  p = powerDecode(0x28, 0x00, 255); CHECK(p.percent == -1);

  // brightness and the battery saver
  CHECK(brightnessLevel(100, false) == 255 && brightnessLevel(10, false) == 25 && brightnessLevel(-5, false) == 25 && brightnessLevel(900, false) == 255);
  for (int b = 10; b <= 100; b++) CHECK(brightnessLevel(b, true) >= 8 && brightnessLevel(b, true) < brightnessLevel(b, false) && brightnessLevel(b, false) >= brightnessLevel(b - 1, false));
  CHECK(saverFromName("always") == SAVER_ON && saverFromName("x") == -1 && saverFromName(nullptr) == -1 && saverStep(0, -1) == SAVER_OFF && !strcmp(saverName(9), "Auto"));
  PowerInfo cable = powerDecode(0x28, 0x20, 64), battery = powerDecode(0x08, 0x48, 64), unknown = powerDecode(-1, 0, 0);
  CHECK(onBattery(battery) && !onBattery(cable) && !onBattery(unknown));
  CHECK(savingNow(SAVER_AUTO, battery) && !savingNow(SAVER_AUTO, cable) && !savingNow(SAVER_AUTO, unknown) && savingNow(SAVER_ON, cable) && !savingNow(SAVER_OFF, battery));
  for (int saves = 0; saves < 2; saves++) for (int bat = 0; bat < 2; bat++) for (int still = 0; still < 2; still++) for (int d = 0; d < 4; d++) {
    PowerPlan q = planFor(saves, bat, (Doing)d, still);
    CHECK(q.cpuMhz == 80 || q.cpuMhz == 160 || q.cpuMhz == 240);
    CHECK(q.idleAfter > DROWSY_MS && (!q.darkAfter || q.darkAfter > q.idleAfter) && q.nap <= 15);
    if (d == DOING_WORK) CHECK(q.cpuMhz == 240 && !q.radioNaps && !q.nap && q.frameGap == 45);          // using it is never slowed down
    if (!saves) CHECK(q.cpuMhz == 240 && !q.radioNaps && q.retryGap == 3000 && (q.darkAfter != 0) == (bat != 0));
    if (saves) CHECK(q.darkAfter == SAVER_OFF_MS && planFor(false, bat, (Doing)d, still).idleAfter > q.idleAfter);
    if (d) { PowerPlan busier = planFor(saves, bat, (Doing)(d - 1), still); CHECK(q.cpuMhz <= busier.cpuMhz && q.frameGap >= busier.frameGap && q.retryGap >= busier.retryGap); }
  }

  // touch
  int x = -1, y = -1;
  uint8_t ok[5] = {1, 0x80 | 0x01, 0x20, 0x01, 0x00}; CHECK(touchDecode(ok, 410, 502, x, y) && x == 288 && y == 256);
  uint8_t none[5] = {0, 0x80, 10, 0, 10}, up[5] = {1, 0x40, 10, 0, 10}, ones[5] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF}, far[5] = {1, 0x8F, 0xFF, 0x0F, 0xFF};
  CHECK(!touchDecode(none, 410, 502, x, y) && !touchDecode(up, 410, 502, x, y) && !touchDecode(ones, 410, 502, x, y) && !touchDecode(far, 410, 502, x, y));
  CHECK(swipeSide(300, 200, 100, 210) == -1 && swipeSide(100, 200, 300, 190) == 1 && swipeSide(100, 100, 140, 100) == 0 && swipeSide(100, 100, 200, 300) == 0);

  // the springs: they reach the pose, stay finite, and never jump, whatever the clock does
  Pose a = poseFor(LOOK_IDLE, 0.1f, 0), b = poseFor(LOOK_HAPPY, 0.1f, 0);
  settle(); rigStep(a, 1.0f); CHECK(rig.now.eyeH == a.eyeH);
  float worst = 0, before = rig.now.eyeH;
  for (int i = 1; i <= 40; i++) { rigStep(b, 1.0f + i * 0.045f); worst = max(worst, fabsf(rig.now.eyeH - before)); before = rig.now.eyeH; }
  CHECK(worst > 2 && worst < 16);
  CHECK(fabsf(rig.now.mouthW - b.mouthW) < 0.5f && fabsf(rig.now.joy - 1) < 0.02f);
  rigStep(a, 0.0f); CHECK(fabsf(rig.now.mouthW - b.mouthW) < 8);                     // the animation clock started again
  rigStep(a, 0.2f); rigStep(a, 0.45f);
  for (const float *f = &rig.now.eyeW; f < &rig.now.eyeW + POSE_N; f++) CHECK(std::isfinite(*f) && fabsf(*f) < 1000);
  rigStep(b, 50.0f); CHECK(rig.now.mouthW == b.mouthW);                              // a long pause: straight there
  int acts = 0, last = -1, blinks = 0;
  bool shut = false;
  for (float s = 0; s < 600; s += 0.045f) {
    int act = idleAct(s);
    if (act >= 0 && act != last) { acts |= 1 << act; last = act; }
    bool c = blinkNow(s) < 0.5f;
    CHECK(blinkNow(s) > 0 && blinkNow(s) <= 1);
    if (c && !shut) blinks++;
    shut = c;
  }
  CHECK(acts == 0xFF && blinks > 120 && blinks < 320);
  for (int s = 1; s < 400; s++) CHECK(idleAct(s * 5 + 1.0f) != idleAct((s - 1) * 5 + 1.0f) || s % 8 == 0);

  // the edge of the glass: closed, even steps, always the same distance inside
  float px0, py0, px1, py1;
  for (float in = 14; in < 60; in += 8) {
    rimPoint(0, in, px0, py0);
    CHECK(fabsf(px0 - LCD_WIDTH / 2.0f) < 1 && fabsf(py0 - in) < 1);
    float shortest = 1e9f, longest = 0;
    for (int i = 1; i <= 360; i++) {
      rimPoint(i / 360.0f, in, px1, py1);
      float d = hypotf(px1 - px0, py1 - py0);
      shortest = min(shortest, d); longest = max(longest, d);
      CHECK(onGlass((int)px1, (int)py1));
      px0 = px1; py0 = py1;
    }
    CHECK(shortest > 2 && longest < 5.2f && longest < shortest * 1.2f);
  }

  // the full-size face: every expression, and every change from one to another
  for (int from = 0; from < LOOK_COUNT; from++) for (int to = 0; to < LOOK_COUNT; to++) {
    settle();
    for (int i = 0; i < 24; i++) {
      faceTime = 40.0f + from * 7 + to * 3 + i * (from == to ? 0.21f : 0.045f);
      faceKind = i < 4 ? from : to;
      raster.fillScreen(0);
      pen.place(0, 0, 0, (LCD_HEIGHT - 466) / 2, 1.0f, false);
      drawKind();
      if (faceKind < 4) captionLines(view().reply, 360, 380, C_DIM);
      pen.reset();
      char n[24]; snprintf(n, sizeof(n), "full%d", from);
      const char *f = folder; if (i != 5 || from != to) folder = nullptr;
#if SCREEN_ROUND
      if (faceKind < 4) for (const TextBox &b : raster.texts) {      // the answer must not touch the ring
        float dx = max(fabsf(b.x - LCD_WIDTH / 2.0f), fabsf(b.x + b.w - LCD_WIDTH / 2.0f)), dy = b.y + b.h - LCD_HEIGHT / 2.0f;
        CHECK(dx * dx + dy * dy < 211.0f * 211.0f);
      }
#endif
      done(n);
      folder = f;
    }
  }
  for (int kind = 0; kind < 2; kind++) for (int i = 0; i < 24; i++) {
    raster.fillScreen(0);
    float pop = kind ? 0.82f + i * 0.0092f : 1.0f;
    pen.place(CX, FACE_CY, CX, LCD_HEIGHT / 2, pop, false);
    if (kind == 0) faceOffline(1.7f + i * 0.2f, "Looking for JazAI here"); else faceReminder(1.7f + i * 0.2f, "call the dentist about the appointment on Monday");
    pen.reset();
    const char *f = folder; if (i != 20) folder = nullptr;
    done(kind ? "reminder" : "offline");
    folder = f;
  }
  settle(); faceKind = LOOK_IDLE;
  for (int i = 0; i <= 20; i++) {                                  // getting drowsy, with a yawn
    faceTime = 60 + i * 0.4f; drowsy = i / 20.0f;
    raster.fillScreen(0); pen.place(0, 0, 0, (LCD_HEIGHT - 466) / 2, 1.0f, false); drawKind(); pen.reset();
    const char *f = folder; if (i != 11) folder = nullptr;
    done("drowsy"); folder = f;
  }
  drowsy = 0;

  // the idle screens: two hours of drifting, with every kind of content, coming from every home screen
  CHECK(idleFromName("orbit") == IDLE_ORBIT && idleFromName("x") == -1 && idleFromName(nullptr) == -1 && idleStep(0, -1) == IDLE_OFF && idleStep(IDLE_OFF, 1) == 0 && !strcmp(idleName(99), "Dream"));
  for (int kind = 0; kind < IDLE_OFF; kind++) {
    std::vector<int> lit(LCD_WIDTH * LCD_HEIGHT, 0);
    int seen = 0;
    for (int i = 0; i < 900; i++) {
      HomeView w = view();
      float since = i < 60 ? i * 0.045f : i * 8.0f;
      w.seconds = fmodf(i * 7.3f, 60);
      w.hour = i % 24; w.minute = i % 60;
      if (i % 5 == 1) { w.battery = 9; w.clock24 = true; }
      if (i % 5 == 2) w.paired = false;
      if (i % 5 == 3) { w.timeKnown = false; w.paired = i % 2; }
      raster.fillScreen(0);
      if (i < 60) faceTime = 100 + since; else faceTime = 100 + since + (i % 7) * 0.31f;
      FaceSpot home = homeSpot(i % LAYOUT_COUNT), s = drawIdleScreen(kind, w, faceTime, since, home);
      if (i == 0) CHECK(fabsf(s.x - home.x) < 1 && fabsf(s.y - home.y) < 1 && fabsf(s.k - home.k) < 0.01f);      // starts exactly where the face was
      const char *f = folder; if (i != 200 && i != 202 && i != 203) folder = nullptr;
      char n[32]; snprintf(n, sizeof(n), "idle%d-%d", kind, i);
      done(n); folder = f;
      if (i >= 60) { seen++; for (size_t q = 0; q < lit.size(); q++) if (raster.px[q]) lit[q]++; }
    }
    int most = 0;
    for (int q : lit) most = max(most, q);
    if (kind != IDLE_ORBIT) CHECK(most < seen * 3 / 4);            // no pixel stays lit most of the time
  }

  // every layout with ordinary, empty, extreme and busy content
  for (int layout = LAYOUT_CLOCK; layout < LAYOUT_COUNT; layout++) {
    faceKind = 0; faceTime = 1.7f; settle();
    v = view(); home(layout, v, "normal");
    v = view(); memset(&v, 0, sizeof(v)); v.battery = -1; v.heard = v.reply = v.note = ""; v.hasSlot = HAS_SD; home(layout, v, "empty");
    v = view(); v.hour = 9; v.battery = 100; v.charging = true; v.shift = 4; memset(v.ssid, 'W', 32); v.ssid[32] = 0; v.cardFreeMb = 4000000; v.heard = "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW"; v.reply = "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW"; home(layout, v, "extreme");
    v = view(); v.shift = -4; v.clock24 = true; v.hour = 8; v.battery = 9; v.note = "Cannot reach the PC because it is asleep"; v.noteColor = C_ERROR; faceKind = 1; settle(); home(layout, v, "busy");
    v = view(); v.dim = true; faceKind = LOOK_SLEEPY; settle(); home(layout, v, "dim");
    for (faceKind = 0; faceKind < LOOK_COUNT; faceKind++) { settle(); for (int i = 0; i < 24; i++) { faceTime = 100 + i * 0.2f; const char *f = folder; folder = nullptr; home(layout, view(), "anim"); folder = f; } }
  }

  // the settings page with everything on it
  static DeviceView d;
  static NetProfile nets[MAX_NETS];
  for (int i = 0; i < MAX_NETS; i++) { profileDefaults(nets[i], i, 3920); snprintf(nets[i].ssid, sizeof(nets[i].ssid), "Network number %d with a long", i); strcpy(nets[i].pass, "12345678"); if (!nets[i].host[0]) strcpy(nets[i].host, "auto"); nets[i].used = true; }
  strcpy(d.status, "Ready"); d.paired = true; strcpy(d.ssid, "HomeNet"); d.rssi = -50; strcpy(d.host, "auto"); d.port = 3920; d.autoMode = true; d.nets = nets; d.nNets = MAX_NETS; d.volume = 80;
  d.checkRan = true; d.nResults = 4; for (int i = 0; i < 4; i++) { d.results[i].profile = (int8_t)i; d.results[i].score = 80; d.results[i].rssi = -50; }
  strcpy(d.mac, "AA:BB:CC:DD:EE:FF"); d.touchOk = true; strcpy(d.layout, "Clock"); strcpy(d.idle, "Dream"); d.brightness = 100; strcpy(d.saver, "Always"); d.battery = 76; d.hasSlot = HAS_SD; d.cardIn = true; strcpy(d.card, "28.9 GB free");
  static PageRow rows[PAGE_MAX_ROWS];
  int n = buildRows(d, rows);
  CHECK(n < PAGE_MAX_ROWS);
  int layoutRow = -1, idleRow = -1;
  for (int i = 0; i < n; i++) if (rows[i].action == ACT_IDLE_PREV) idleRow = i;
  CHECK(idleRow > 0 && ACT_IDLE_NEXT == ACT_IDLE_PREV + 1 && ACT_BRIGHT_UP == ACT_BRIGHT_DOWN + 1 && ACT_SAVER_NEXT == ACT_SAVER_PREV + 1);
  for (int i = 0; i < n; i++) if (rows[i].action == ACT_LAYOUT_PREV) layoutRow = i;
  CHECK(layoutRow > 0 && ACT_LAYOUT_NEXT == ACT_LAYOUT_PREV + 1);
  for (float s = 0; s <= pageMaxScroll(rows, n); s += 60) {
    raster.fillScreen(0);
    drawSettings(rows, n, s, -1);
    if (raster.outside > 200000) CHECK(false);
    raster.outside = 0;
    std::vector<TextBox> keep;                                        // rows that scrolled under the title or the Back button are covered
    for (const TextBox &b : raster.texts) if (b.y >= PG_TOP + 6 && b.y + b.h <= PG_BOTTOM - 6) keep.push_back(b);
    raster.texts = keep;
    char name[24]; snprintf(name, sizeof(name), "settings%d", (int)s / 60);
    done(name);
  }
  CHECK(hitSettings(rows, n, 0, BACK_X + 20, BACK_Y + 10).action == ACT_BACK);
  CHECK(frames > 600);
  if (!failures) printf("OK\n");
  return failures ? 1 : 0;
}
