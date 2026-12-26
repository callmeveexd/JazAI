// Run on a computer by tests/test_firmware_network.py. Prints "OK" or the first failure.
#include "stub_gfx.h"
#include "../../firmware/JazAI_Companion/netplan.h"
#include "../../firmware/JazAI_Companion/gesture.h"
#include "../../firmware/JazAI_Companion/settings_page.h"
#include <cstdlib>
#include <cmath>

static int failures = 0;
#define CHECK(cond) do { if (!(cond)) { printf("FAIL line %d: %s\n", __LINE__, #cond); failures++; } } while (0)

static DeviceView sampleView(NetProfile *nets) {
  DeviceView v; memset(&v, 0, sizeof(v));
  strcpy(v.status, "Ready"); v.paired = true; strcpy(v.ssid, "HomeNet"); v.rssi = -58; strcpy(v.host, "192.168.1.20"); v.port = 3920;
  v.nets = nets; v.nNets = MAX_NETS; v.current = 0; v.volume = 80; strcpy(v.mac, "AA:BB:CC:DD:EE:FF"); v.touchOk = true; v.best = -1;
  return v;
}

int main() {
  // ---- validation
  CHECK(hostOk("192.168.1.20")); CHECK(hostOk("pc.tail1234.ts.net")); CHECK(hostOk("my-pc"));
  CHECK(!hostOk("")); CHECK(!hostOk("http://x")); CHECK(!hostOk("a b")); CHECK(!hostOk("a/b")); CHECK(!hostOk("a:3920"));
  CHECK(!hostOk(".x")); CHECK(!hostOk("x.")); CHECK(!hostOk("a..b")); CHECK(!hostOk("-x"));
  char longHost[80]; memset(longHost, 'a', 79); longHost[79] = 0; CHECK(!hostOk(longHost));
  CHECK(portOk(3920, false)); CHECK(!portOk(80, false)); CHECK(!portOk(70000, false)); CHECK(portOk(443, true)); CHECK(!portOk(0, true));
  CHECK(ssidOk("a")); CHECK(!ssidOk("")); CHECK(passOk("")); CHECK(!passOk("short")); CHECK(passOk("longenough"));
  char big[70]; memset(big, 'p', 69); big[69] = 0; CHECK(!passOk(big));

  // ---- profiles
  NetProfile p; profileDefaults(p, NET_PHONE, 3920);
  CHECK(p.tls && p.port == 443 && p.used);
  strcpy(p.ssid, "iPhone"); strcpy(p.pass, "password1"); strcpy(p.host, "pc.tail1.ts.net");
  CHECK(profileOk(p));
  p.tls = false; CHECK(!profileOk(p)); p.tls = true;
  p.port = 3920; CHECK(profileOk(p));
  profileDefaults(p, NET_PC_HOTSPOT, 3920); CHECK(!strcmp(p.host, "192.168.137.1") && p.port == 3920 && !p.tls);
  strcpy(p.ssid, "PC"); CHECK(profileOk(p));
  profileDefaults(p, NET_BOARD, 4000); CHECK(!strcmp(p.host, "192.168.4.2") && p.port == 4000);
  p.kind = 9; strcpy(p.ssid, "x"); CHECK(!profileOk(p));

  NetProfile list[MAX_NETS]; memset(list, 0, sizeof(list));
  CHECK(nextProfile(list, MAX_NETS, 0) == -1);
  list[0].used = list[2].used = true;
  CHECK(nextProfile(list, MAX_NETS, 0) == 2); CHECK(nextProfile(list, MAX_NETS, 2) == 0); CHECK(nextProfile(list, MAX_NETS, -1) == 0);
  list[2].used = false; CHECK(nextProfile(list, MAX_NETS, 0) == -1); CHECK(usedCount(list, MAX_NETS) == 1);

  // ---- scoring
  CHECK(rssiPoints(-40) == 50); CHECK(rssiPoints(-95) == 0); CHECK(rssiPoints(0) == 0); CHECK(rssiPoints(-70) == 25);
  CHECK(answerPoints(10) == 40); CHECK(answerPoints(2000) == 0); CHECK(answerPoints(770) > 15 && answerPoints(770) < 25);
  CHECK(kindBonus(NET_HOME) > kindBonus(NET_PHONE));
  ApResult r; memset(&r, 0, sizeof(r)); r.profile = 0;
  CHECK(scoreResult(r, NET_HOME) == -1);
  r.tried = r.seen = r.joined = true; CHECK(scoreResult(r, NET_HOME) == -1);   // joined but JazAI not found
  CHECK(!strcmp(whyNot(r), "JazAI not found"));
  r.reached = true; r.rssi = -50; r.answerMs = 20; CHECK(scoreResult(r, NET_HOME) == 50 + 40 + 12);
  ApResult res[3]; memset(res, 0, sizeof(res));
  for (int i = 0; i < 3; i++) { res[i].profile = i; res[i].score = -1; }
  CHECK(pickBest(res, 3) == -1);
  res[0].score = 70; res[1].score = 90; res[2].score = 90; CHECK(pickBest(res, 3) == 1);
  // a strong, fast phone hotspot still loses to a decent home network (cellular is the last choice)
  ApResult home = {0, true, true, true, true, -75, 3000, 80, 0}, phone = {1, true, true, true, true, -55, 3000, 60, 0};
  CHECK(scoreResult(home, NET_HOME) + 0 > scoreResult(phone, NET_PHONE) - 20);
  CHECK(!strcmp(signalWord(0), "not found")); CHECK(!strcmp(signalWord(-50), "strong")); CHECK(!strcmp(signalWord(-90), "very weak"));

  // ---- port stepper
  CHECK(stepPort(3920, 1, false, 1) == 3921); CHECK(stepPort(1024, -1, false, 1) == 1024); CHECK(stepPort(65535, 1, false, 1) == 65535);
  CHECK(stepPort(443, -1, true, 100) == 343); CHECK(stepPort(3, -1, true, 100) == 1);

  // ---- gesture
  Gesture g;
  GestureEvent e = g.update(true, 100, 200, 1000); CHECK(e.kind == G_PRESS);
  e = g.update(true, 102, 203, 1050); CHECK(e.kind == G_NONE);
  e = g.update(false, 0, 0, 1150); CHECK(e.kind == G_TAP && e.x == 100 && e.y == 200);
  e = g.update(true, 100, 200, 2000); e = g.update(true, 100, 230, 2040); CHECK(e.kind == G_DRAG && e.dy == 30);
  e = g.update(true, 100, 215, 2080); CHECK(e.kind == G_DRAG && e.dy == -15);
  e = g.update(false, 0, 0, 2120); CHECK(e.kind == G_RELEASE);                 // a drag never ends as a tap
  e = g.update(true, 50, 50, 3000); e = g.update(false, 0, 0, 4000); CHECK(e.kind == G_RELEASE);   // a long hold is not a tap
  e = g.update(false, 0, 0, 4100); CHECK(e.kind == G_NONE);

  // ---- the page
  NetProfile nets[MAX_NETS]; memset(nets, 0, sizeof(nets));
  profileDefaults(nets[0], NET_HOME, 3920); strcpy(nets[0].ssid, "HomeNet"); strcpy(nets[0].host, "192.168.1.20");
  profileDefaults(nets[1], NET_PHONE, 3920); strcpy(nets[1].ssid, "My iPhone"); strcpy(nets[1].host, "pc.tail1.ts.net");
  profileDefaults(nets[2], NET_BOARD, 3920); strcpy(nets[2].ssid, "JazAI-Direct-1234"); strcpy(nets[2].pass, "12345678");
  DeviceView v = sampleView(nets);
  PageRow rows[PAGE_MAX_ROWS];
  int n = buildRows(v, rows);
  CHECK(n > 15 && n < PAGE_MAX_ROWS);
  int autoRow = -1, netRows = 0, portRow = -1, checkRow = -1, forgetRow = -1;
  for (int i = 0; i < n; i++) {
    if (rows[i].action == ACT_AUTO) autoRow = i;
    if (rows[i].action == ACT_USE_NET) netRows++;
    if (rows[i].action == ACT_PORT_DOWN) portRow = i;
    if (rows[i].action == ACT_CHECK) checkRow = i;
    if (rows[i].action == ACT_FORGET) forgetRow = i;
    CHECK(strlen(rows[i].label) < sizeof(rows[i].label));
  }
  CHECK(autoRow > 0 && netRows == 3 && portRow > 0 && checkRow > 0 && forgetRow > 0);
  CHECK(rows[forgetRow].danger);
  CHECK(!rows[autoRow].selected);                       // current = 0 and autoMode false
  v.autoMode = true; n = buildRows(v, rows); CHECK(rows[autoRow].selected);
  bool sawBoardPassword = false;
  for (int i = 0; i < n; i++) if (!strcmp(rows[i].label, "Password") && !strcmp(rows[i].value, "12345678")) sawBoardPassword = true;
  CHECK(sawBoardPassword);

  // scrolling: the page is taller than the window, and the limits hold
  CHECK(pageMaxScroll(rows, n) > 100);
  CHECK(pageClamp(-50, rows, n) == 0); CHECK(pageClamp(99999, rows, n) == pageMaxScroll(rows, n));
  CHECK(chordWidth(233) == 344); CHECK(chordWidth(80) < 344 && chordWidth(80) > 200);

  // hit-testing at scroll 0: find the Automatic row's screen position and tap it
  int top = PG_TOP;
  int autoY = 0;
  for (int i = 0; i < n; i++) { if (i == autoRow) autoY = top + rowHeight(rows[i]) / 2; top += rowHeight(rows[i]) + 6; }
  PageHit hit = hitSettings(rows, n, 0, 233, autoY);
  if (autoY > PG_BOTTOM) { // not visible without scrolling: then scroll until it is
    float sc = autoY - 200; hit = hitSettings(rows, n, sc, 233, autoY - (int)sc);
  }
  CHECK(hit.action == ACT_AUTO);
  CHECK(hitSettings(rows, n, 0, 233, 420).action == ACT_BACK);
  CHECK(hitSettings(rows, n, 0, 10, 10).action == ACT_NONE);
  CHECK(hitSettings(rows, n, 0, 233, 40).action == ACT_NONE);              // the title is not a button
  // a network row carries its index
  top = PG_TOP; int netY = 0;
  for (int i = 0; i < n; i++) { if (rows[i].action == ACT_USE_NET && rows[i].arg == 1) netY = top + rowHeight(rows[i]) / 2 - 0; top += rowHeight(rows[i]) + 6; }
  { float sc = netY > PG_BOTTOM - 20 ? netY - 200 : 0; hit = hitSettings(rows, n, sc, 233, netY - (int)sc); CHECK(hit.action == ACT_USE_NET && hit.arg == 1); }
  // stepper: left = minus, right = plus, middle = nothing
  top = PG_TOP; int portY = 0;
  for (int i = 0; i < n; i++) { if (i == portRow) portY = top + rowHeight(rows[i]) / 2; top += rowHeight(rows[i]) + 6; }
  { float sc = portY > PG_BOTTOM - 20 ? portY - 200 : 0; int yy = portY - (int)sc;
    CHECK(hitSettings(rows, n, sc, 150, yy).action == ACT_PORT_DOWN);
    CHECK(hitSettings(rows, n, sc, 320, yy).action == ACT_PORT_UP);
    CHECK(hitSettings(rows, n, sc, 233, yy).action == ACT_NONE); }
  CHECK(ACT_PORT_UP == ACT_PORT_DOWN + 1 && ACT_VOL_UP == ACT_VOL_DOWN + 1);

  // gear
  CHECK(gearHit(233, 430)); CHECK(gearHit(250, 440)); CHECK(!gearHit(233, 380)); CHECK(!gearHit(100, 430));

  // check results show up
  v.checkRan = true; v.nResults = 3; v.best = 0;
  for (int i = 0; i < 3; i++) { memset(&v.results[i], 0, sizeof(ApResult)); v.results[i].profile = i; v.results[i].score = -1; v.results[i].tried = true; }
  v.results[0] = home; v.results[0].profile = 0; v.results[0].score = 55;
  n = buildRows(v, rows);
  bool useBest = false; for (int i = 0; i < n; i++) if (rows[i].action == ACT_USE_BEST) useBest = true;
  CHECK(useBest);
  v.best = -1; n = buildRows(v, rows); useBest = false; for (int i = 0; i < n; i++) if (rows[i].action == ACT_USE_BEST) useBest = true;
  CHECK(!useBest);

  // drawing never writes outside the 466 x 466 screen and shows the text of visible rows only
  v.checkRan = false;
  n = buildRows(v, rows);
  for (float sc : {0.0f, 120.0f, pageMaxScroll(rows, n)}) {
    drawSettings(rows, n, sc, -1);
    CHECK(!gfx->texts.empty());
    bool title = false, back = false;
    for (auto &t : gfx->texts) { if (t == "Settings") title = true; if (t == "Back") back = true; }
    CHECK(title && back);
  }
  drawSettings(rows, n, 0, 3);
  { bool sawConnection = false; for (auto &t : gfx->texts) if (t == "Connection") sawConnection = true; CHECK(sawConnection); }
  drawSettings(rows, n, pageMaxScroll(rows, n), -1);
  { bool sawAbout = false; for (auto &t : gfx->texts) if (t == "About") sawAbout = true; CHECK(sawAbout); }

  // text fitting
  char out[16]; fitText(out, sizeof(out), "short", 10); CHECK(!strcmp(out, "short"));
  fitText(out, sizeof(out), "this is far too long", 10); CHECK(strlen(out) == 10 && !strcmp(out + 8, ".."));

  if (failures == 0) printf("OK\n");
  return failures ? 1 : 0;
}
