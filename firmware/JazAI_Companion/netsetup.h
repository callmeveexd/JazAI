#pragma once
// Networks, the settings page, "Check access point" and the phone setup page. Everything that touches the Wi-Fi
// radio, the saved settings and the touch screen for the new settings feature lives here; the rules and the drawing
// are in netplan.h and settings_page.h (which are tested on a computer).
//
// Needs from the sketch (all defined before this file is included): prefs, wifiSsid, wifiPass, pcHost, token, net,
// wsUp, paired, pairingShown, listening, playing, everPaired, dimmed, lastTry, lastActivity, status, mode,
// MODE_PORTAL, MODE_RUN, web, apName, apPass, codecHandle, volumeSetting, setStatus(), showError(), wsDrop(),
// wsConnectTo(), wakeScreen(), active(), reminderUntil, pairingShown.

#include <time.h>
#include "touch.h"
#include "settings_page.h"

void startPortal();
bool discoverPc(char *host, size_t hostSize, uint16_t *port, uint32_t waitMs);   // devserial.h
void setLayout(int i);                                                            // the sketch

NetProfile nets[MAX_NETS];
int curNet = 0;                    // the network in use
bool autoMode = true;              // true: try the saved networks in turn when one fails
uint32_t netFailSince = 0;
bool boardApOn = false;

bool settingsOpen = false;
uint32_t pageTouchedAt = 0;       // the last touch on the settings page
float pageScroll = 0;
int pagePressed = -1;
PageRow pageRows[PAGE_MAX_ROWS];
int pageRowCount = 0;
DeviceView view;
ApResult apResults[MAX_NETS];
int apCount = 0, apBest = -1;
bool apRan = false, apRunning = false;
bool forgetArmed = false;
uint32_t forgetArmedAt = 0;
bool netDirty = false;             // the port was changed: reconnect when the page closes
uint32_t holdStart = 0, lastRepeat = 0;

// ------------------------------------------------------------------ saved networks
static void keyFor(char *out, size_t size, int i, char field) { snprintf(out, size, "n%d%c", i, field); }

void saveNets() {
  char k[8];
  for (int i = 0; i < MAX_NETS; i++) {
    keyFor(k, sizeof(k), i, 'u'); prefs.putBool(k, nets[i].used);
    if (!nets[i].used) continue;
    keyFor(k, sizeof(k), i, 's'); prefs.putString(k, nets[i].ssid);
    keyFor(k, sizeof(k), i, 'w'); prefs.putString(k, nets[i].pass);
    keyFor(k, sizeof(k), i, 'h'); prefs.putString(k, nets[i].host);
    keyFor(k, sizeof(k), i, 'o'); prefs.putUShort(k, nets[i].port);
    keyFor(k, sizeof(k), i, 'k'); prefs.putUChar(k, nets[i].kind);
  }
  prefs.putInt("mode", autoMode ? -1 : curNet);
  prefs.putInt("last", curNet);
  prefs.putInt("vol", volumeSetting);
}

void applyCurrent() {
  wifiSsid = nets[curNet].ssid;
  wifiPass = nets[curNet].pass;
  pcHost = nets[curNet].host;
}

// Returns true when there is at least one usable network.
bool loadNets() {
  memset(nets, 0, sizeof(nets));
  int found = 0;
  char k[8];
  for (int i = 0; i < MAX_NETS; i++) {
    keyFor(k, sizeof(k), i, 'u');
    if (!prefs.getBool(k, false)) continue;
    NetProfile &p = nets[i];
    p.used = true;
    keyFor(k, sizeof(k), i, 'k'); p.kind = prefs.getUChar(k, NET_HOME);
    p.tls = kindUsesTls(p.kind);
    keyFor(k, sizeof(k), i, 'o'); p.port = prefs.getUShort(k, defaultPort(p.kind, SERVER_PORT));
    keyFor(k, sizeof(k), i, 's'); strlcpy(p.ssid, prefs.getString(k, "").c_str(), sizeof(p.ssid));
    keyFor(k, sizeof(k), i, 'w'); strlcpy(p.pass, prefs.getString(k, "").c_str(), sizeof(p.pass));
    keyFor(k, sizeof(k), i, 'h'); strlcpy(p.host, prefs.getString(k, "").c_str(), sizeof(p.host));
    if (profileOk(p)) found++; else p.used = false;
  }
  if (!found) {   // settings saved by the first firmware: one Wi-Fi and one PC address
    String s = prefs.getString("ssid", ""), h = prefs.getString("host", "");
    if (s.length() && h.length()) {
      profileDefaults(nets[0], NET_HOME, SERVER_PORT);
      strlcpy(nets[0].ssid, s.c_str(), sizeof(nets[0].ssid));
      strlcpy(nets[0].pass, prefs.getString("pass", "").c_str(), sizeof(nets[0].pass));
      strlcpy(nets[0].host, h.c_str(), sizeof(nets[0].host));
      if (profileOk(nets[0])) found = 1; else nets[0].used = false;
    }
  }
  volumeSetting = constrain(prefs.getInt("vol", SPEAKER_VOLUME), 0, 100);
  int m = prefs.getInt("mode", -1), last = prefs.getInt("last", 0);
  autoMode = (m < 0 || m >= MAX_NETS || !nets[m].used);
  curNet = autoMode ? last : m;
  if (curNet < 0 || curNet >= MAX_NETS || !nets[curNet].used) curNet = max(0, nextProfile(nets, MAX_NETS, -1));
  if (found) applyCurrent();
  return found > 0;
}

// ------------------------------------------------------------------ secure connection support
bool ensureTime() {
  if (time(nullptr) > 1700000000) return true;       // the clock is already set (late 2023 or later)
  configTime(0, 0, "pool.ntp.org", "time.google.com");
  uint32_t t0 = millis();
  while (time(nullptr) < 1700000000 && millis() - t0 < 6000) delay(100);
  return time(nullptr) > 1700000000;
}

// ------------------------------------------------------------------ keeping the link up
bool linkUp() {
  if (nets[curNet].kind == NET_BOARD) return WiFi.softAPgetStationNum() > 0;
  return WiFi.status() == WL_CONNECTED;
}

void ensureBoardAp() {
  if (boardApOn) return;
  WiFi.mode(WIFI_AP);
  WiFi.softAP(nets[curNet].ssid, nets[curNet].pass[0] ? nets[curNet].pass : NULL);
  boardApOn = true;
}

// Switch the live connection to saved network i.
void useNet(int i) {
  if (i < 0 || i >= MAX_NETS || !nets[i].used) return;
  curNet = i;
  applyCurrent();
  wsDrop();
  paired = false;
  lastTry = 0;
  netFailSince = 0;
  boardApOn = false;
  WiFi.disconnect();
  WiFi.softAPdisconnect(true);
  if (nets[i].kind != NET_BOARD) WiFi.mode(WIFI_STA);
}

void maybeFallback(uint32_t now) {
  if (!autoMode || usedCount(nets, MAX_NETS) < 2 || settingsOpen || apRunning || mode != MODE_RUN) return;
  if (!netFailSince) netFailSince = now;
  if (now - netFailSince > max((uint32_t)FALLBACK_AFTER_MS, 2 * plan.joinGap)) {
    int next = nextProfile(nets, MAX_NETS, curNet);
    netFailSince = now;
    if (next >= 0) useNet(next);
  }
}

void netLinkDown(uint32_t now) {            // no Wi-Fi (or nobody has joined the board's own Wi-Fi yet)
  if (wsUp) wsDrop();
  if (!netFailSince) netFailSince = now;
  if (nets[curNet].kind == NET_BOARD) {
    setStatus("Waiting for the PC to join");
    ensureBoardAp();
  } else {
    setStatus("Joining Wi-Fi");
    if (now - lastTry > plan.joinGap || lastTry == 0) { lastTry = now; WiFi.disconnect(); WiFi.begin(wifiSsid.c_str(), wifiPass.c_str()); }
  }
  maybeFallback(now);
}

void noteReachFail(uint32_t now) { if (!netFailSince) netFailSince = now; maybeFallback(now); }

void noteGood() {
  netFailSince = 0;
  if (prefs.getInt("last", -1) != curNet) prefs.putInt("last", curNet);
}

// ------------------------------------------------------------------ the settings page
void fillView() {
  memset(&view, 0, sizeof(view));
  strlcpy(view.status, status, sizeof(view.status));
  view.paired = paired;
  if (nets[curNet].kind == NET_BOARD) { strlcpy(view.ssid, nets[curNet].ssid, sizeof(view.ssid)); view.rssi = -50; }
  else if (WiFi.status() == WL_CONNECTED) { strlcpy(view.ssid, WiFi.SSID().c_str(), sizeof(view.ssid)); view.rssi = WiFi.RSSI(); }
  strlcpy(view.host, nets[curNet].host, sizeof(view.host));
  view.port = nets[curNet].port;
  view.tls = nets[curNet].tls;
  view.autoMode = autoMode;
  view.current = curNet;
  view.nets = nets;
  view.nNets = MAX_NETS;
  view.volume = volumeSetting;
  view.checking = apRunning;
  view.checkRan = apRan;
  for (int i = 0; i < apCount; i++) view.results[i] = apResults[i];
  view.nResults = apCount;
  view.best = apBest;
  view.forgetArmed = forgetArmed;
  strlcpy(view.mac, WiFi.macAddress().c_str(), sizeof(view.mac));
  view.touchOk = touchOk;
  view.touchX = touchX; view.touchY = touchY;
  strlcpy(view.layout, layoutName(layoutNow), sizeof(view.layout));
  strlcpy(view.idle, idleName(idleKind), sizeof(view.idle));
  view.brightness = brightPercent;
  strlcpy(view.saver, saverName(saverKind), sizeof(view.saver));
  view.clock24 = clock24;
  view.battery = power.percent; view.charging = power.charging;
  view.hasSlot = HAS_SD; view.cardIn = sdInfo.present;
  if (sdInfo.present) sizeText(view.card, sizeof(view.card), sdInfo.freeMb);
}

void drawSettingsPage() {
  fillView();
  pageRowCount = buildRows(view, pageRows);
  pageScroll = pageClamp(pageScroll, pageRows, pageRowCount);
  drawSettings(pageRows, pageRowCount, pageScroll, pagePressed);
}

void openSettings() {
  if (mode != MODE_RUN || settingsOpen) return;
  settingsOpen = true;
  pageTouchedAt = millis();
  pageScroll = 0; pagePressed = -1; forgetArmed = false; netDirty = false;
  if (listening) { listening = false; face = FACE_IDLE; wsText("{\"type\":\"stop\"}"); }      // otherwise the face would go on listening
  wakeScreen();
}

void closeSettings() {
  if (!settingsOpen) return;
  settingsOpen = false;
  saveNets();
  if (netDirty) { netDirty = false; useNet(curNet); }
  wakeScreen();
}

void drawGearIfAny(uint32_t now) {
  if (!touchOk || mode != MODE_RUN || settingsOpen || pairingShown || listening || playing || dimmed || active(reminderUntil, now)) return;
  gearIcon(GEAR_X, GEAR_Y, 14, RGB565(70, 82, 94));
}

// ------------------------------------------------------------------ Check access point
// Tries every saved network (except the board's own) in turn: is it in range, can the board join it, and does
// JazAI answer at the PC address? Then it ranks them. The live connection is paused while it runs.
void apProgress(const char *text) {
  setStatus(text);
  drawSettingsPage();
  canvas->flush();
}

void runApCheck() {
  apRunning = true; apRan = false; apCount = 0; apBest = -1;
  listening = false;
  wsDrop();
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(150);
  apProgress("Scanning Wi-Fi");
  int found = WiFi.scanNetworks(false, true);
  for (int i = 0; i < MAX_NETS && apCount < MAX_NETS; i++) {
    if (!nets[i].used || nets[i].kind == NET_BOARD) continue;
    ApResult &r = apResults[apCount++];
    memset(&r, 0, sizeof(r));
    r.profile = (int8_t)i; r.score = -1;
    for (int k = 0; k < found; k++) {
      if (WiFi.SSID(k) == String(nets[i].ssid)) {
        int rs = WiFi.RSSI(k);
        if (!r.seen || rs > r.rssi) r.rssi = rs;
        r.seen = true;
      }
    }
  }
  WiFi.scanDelete();
  for (int a = 0; a < apCount; a++) {
    ApResult &r = apResults[a];
    const NetProfile &p = nets[r.profile];
    if (!r.seen) { r.score = -1; continue; }
    char msg[48];
    snprintf(msg, sizeof(msg), "Testing %.30s", p.ssid);
    apProgress(msg);
    r.tried = true;
    uint32_t t0 = millis();
    WiFi.begin(p.ssid, p.pass);
    while (WiFi.status() != WL_CONNECTED && millis() - t0 < 10000) delay(100);
    if (WiFi.status() == WL_CONNECTED) {
      r.joined = true;
      r.joinMs = (int)(millis() - t0);
      r.rssi = WiFi.RSSI();
      NetProfile target = p;
      bool known = true;
      if (!strcmp(p.host, "auto")) known = discoverPc(target.host, sizeof(target.host), &target.port, 1500);   // no fixed address: ask this network
      uint32_t t1 = millis();
      r.reached = known && wsConnectTo(target);
      r.answerMs = (int)(millis() - t1);
      net.stop();
    }
    WiFi.disconnect();
    delay(100);
    r.score = scoreResult(r, p.kind);
  }
  apBest = pickBest(apResults, apCount);
  apRan = true; apRunning = false;
  pageTouchedAt = millis();                       // leave time to read the result
  setStatus("Check finished");
  useNet(curNet);            // go back to the network that was in use
}

// ------------------------------------------------------------------ actions from the page
void doAction(PageHit h, int stride = 1) {
  switch (h.action) {
    case ACT_BACK: closeSettings(); break;
    case ACT_AUTO: autoMode = true; netFailSince = 0; prefs.putInt("mode", -1); break;
    case ACT_USE_NET:
      autoMode = false;
      if (h.arg != curNet) useNet(h.arg);
      prefs.putInt("mode", curNet);
      break;
    case ACT_PORT_DOWN: case ACT_PORT_UP:
      nets[curNet].port = (uint16_t)stepPort(nets[curNet].port, h.action == ACT_PORT_UP ? 1 : -1, nets[curNet].tls, stride);
      netDirty = true;
      break;
    case ACT_VOL_DOWN: case ACT_VOL_UP:
      volumeSetting = constrain(volumeSetting + (h.action == ACT_VOL_UP ? 5 : -5), 0, 100);
      if (codecHandle) es8311_voice_volume_set(codecHandle, volumeSetting, NULL);
      break;
    case ACT_CHECK: if (!apRunning) runApCheck(); break;
    case ACT_USE_BEST:
      if (apBest >= 0) { useNet(apResults[apBest].profile); saveNets(); }
      break;
    case ACT_PHONE_SETUP: closeSettings(); startPortal(); break;
    case ACT_FORGET:
      if (!forgetArmed) { forgetArmed = true; forgetArmedAt = millis(); }
      else {
        forgetArmed = false;
        token = ""; prefs.remove("token");
        wsDrop(); paired = false; everPaired = false;
        setStatus("Pairing forgotten");
      }
      break;
    case ACT_RESTART: saveNets(); ESP.restart(); break;
    case ACT_LAYOUT_PREV: setLayout(layoutStep(layoutNow, -1)); break;
    case ACT_LAYOUT_NEXT: setLayout(layoutStep(layoutNow, 1)); break;
    case ACT_CLOCK_KIND: clock24 = !clock24; prefs.putBool("clock24", clock24); break;
    case ACT_CARD: sdMount(); break;
    case ACT_IDLE_PREV: setIdle(idleStep(idleKind, -1)); break;
    case ACT_IDLE_NEXT: setIdle(idleStep(idleKind, 1)); break;
    case ACT_BRIGHT_DOWN: setBrightnessPercent(brightPercent - 10); break;
    case ACT_BRIGHT_UP: setBrightnessPercent(brightPercent + 10); break;
    case ACT_SAVER_PREV: setSaver(saverStep(saverKind, -1)); break;
    case ACT_SAVER_NEXT: setSaver(saverStep(saverKind, 1)); break;
    case ACT_IDLE_SHOW: closeSettings(); restNow(); break;
    default: break;
  }
}

// Only numbers repeat while + or - is held. The other steppers save each step at once, which would wear the flash.
static bool repeats(uint8_t action) { return action == ACT_PORT_DOWN || action == ACT_VOL_DOWN || action == ACT_BRIGHT_DOWN; }

// Call every pass of loop(). Handles the gear, taps and drags on the page.
void settingsTick(uint32_t now) {
  static bool wasDimmed = false;
  if (settingsOpen) lastActivity = now;                     // never dim or sleep while the page is open ...
  if (forgetArmed && now - forgetArmedAt > 4000) forgetArmed = false;
  if (apRunning) return;
  GestureEvent e = touchPoll(now);
  if (gesture.down) pageTouchedAt = now;
  if (settingsOpen && (int32_t)(now - pageTouchedAt) > SETTINGS_CLOSE_MS) { closeSettings(); return; }      // ... but a forgotten page closes itself
  if (e.kind == G_PRESS) { wasDimmed = dimmed; wakeScreen(); holdStart = now; lastRepeat = now; }
  if (!settingsOpen) {
    bool home = paired && mode == MODE_RUN && !pairingShown && !active(reminderUntil, now);
    if (e.kind == G_RELEASE && !wasDimmed && home) {          // swipe to the side: the next home screen
      int side = swipeSide(gesture.startX, gesture.startY, e.x, e.y);
      if (side) setLayout(layoutStep(layoutNow, -side));
    }
    if (e.kind == G_TAP && !wasDimmed && mode == MODE_RUN && touchOk && !listening && !playing && !pairingShown
        && !active(reminderUntil, now) && gearHit(e.x, e.y)) openSettings();
    return;
  }
  fillView();
  pageRowCount = buildRows(view, pageRows);
  switch (e.kind) {
    case G_PRESS: pagePressed = rowAt(pageRows, pageRowCount, pageScroll, e.x, e.y); break;
    case G_DRAG: pagePressed = -1; pageScroll = pageClamp(pageScroll - e.dy, pageRows, pageRowCount); break;
    case G_TAP: {
      pagePressed = -1;
      PageHit h = hitSettings(pageRows, pageRowCount, pageScroll, e.x, e.y);
      if (h.action != ACT_NONE) doAction(h);
      break;
    }
    case G_RELEASE: pagePressed = -1; break;
    default: break;
  }
  // holding the + or - of a stepper repeats it, faster the longer you hold
  if (gesture.down && !gesture.dragging && pagePressed >= 0 && repeats(pageRows[pagePressed].action) && now - holdStart > 750) {
    uint32_t gap = (now - holdStart > 2500) ? 50 : 140;
    if (now - lastRepeat > gap) {
      lastRepeat = now;
      PageHit h = hitSettings(pageRows, pageRowCount, pageScroll, gesture.startX, gesture.startY);
      if (h.action != ACT_NONE) doAction(h, (now - holdStart > 2500) ? 10 : 1);
    }
  }
}

// ------------------------------------------------------------------ phone setup page (the board's own Wi-Fi)
static String escHtml(const String &s) {
  String o;
  for (size_t i = 0; i < s.length(); i++) {
    char c = s[i];
    if (c == '&') o += "&amp;"; else if (c == '<') o += "&lt;"; else if (c == '>') o += "&gt;";
    else if (c == '"') o += "&quot;"; else if (c == '\'') o += "&#39;"; else o += c;
  }
  return o;
}

static String portalPage(const String &message = "") {
  String p = "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
             "<body style='font-family:sans-serif;max-width:30em;margin:1.5em auto;padding:0 1em'>"
             "<h2>JazAI Board setup</h2>";
  if (message.length()) p += "<p style='color:#b00'><b>" + escHtml(message) + "</b></p>";
  p += "<form method=post action=/save>"
       "<p>Save up to four networks. The board tries them in the order listed (Automatic), or only the one you choose.</p>";
  for (int i = 0; i < MAX_NETS; i++) {
    const NetProfile &n = nets[i];
    p += "<fieldset style='margin:0 0 1em'><legend>Network " + String(i + 1) + "</legend><p>Type<br><select name=k" + String(i) + " style='width:100%'>";
    p += String("<option value=-1") + (n.used ? "" : " selected") + ">(not used)</option>";
    for (int kind = 0; kind <= NET_BOARD; kind++) {
      p += "<option value=" + String(kind) + ((n.used && n.kind == kind) ? " selected" : "") + ">" + kindName(kind) + "</option>";
    }
    p += "</select>"
         "<p>Wi-Fi name<br><input name=s" + String(i) + " style='width:100%' value='" + escHtml(n.used ? n.ssid : "") + "'>"
         "<p>Wi-Fi password<br><input name=w" + String(i) + " type=password style='width:100%' placeholder='" + String(n.used ? "(unchanged)" : "") + "'>"
         "<p>PC address<br><input name=h" + String(i) + " style='width:100%' value='" + escHtml(n.used ? n.host : "") + "'>"
         "<p>Port<br><input name=o" + String(i) + " style='width:100%' value='" + String(n.used ? n.port : 0) + "'>"
         "</fieldset>";
  }
  p += "<p>Use<br><select name=mode style='width:100%'><option value=auto" + String(autoMode ? " selected" : "") + ">Automatic (try each in turn)</option>";
  for (int i = 0; i < MAX_NETS; i++) p += "<option value=" + String(i) + ((!autoMode && curNet == i) ? " selected" : "") + ">Only network " + String(i + 1) + "</option>";
  p += "</select><p><button>Save and restart</button></form>"
       "<p style='color:#555;font-size:90%'><b>Home Wi-Fi</b>: leave the PC address blank and the board finds JazAI by itself (JazAI: Settings &gt; Companion, both boxes ticked). Or type the PC's address on that network (on the PC: Win+R, cmd, ipconfig, IPv4 address).<br>"
       "<b>PC hotspot</b>: turn on Mobile hotspot in Windows; the PC address is 192.168.137.1.<br>"
       "<b>Phone hotspot</b>: the name and password of your iPhone or Android hotspot, and the secure internet address from Tailscale Funnel (for example pc-name.tail1234.ts.net) with port 443. See docs/companion-phone.md.<br>"
       "<b>Board Wi-Fi</b>: leave the name and password blank; the board makes its own Wi-Fi (shown on its Settings page) and the PC joins it. The PC address is normally 192.168.4.2.<br>"
       "A blank password keeps the saved one. Passwords are never shown here.</p>";
  return p;
}

static void portalSave() {
  NetProfile next[MAX_NETS];
  memset(next, 0, sizeof(next));
  String errors;
  int good = 0;
  uint8_t mac[6];
  WiFi.macAddress(mac);
  for (int i = 0; i < MAX_NETS; i++) {
    String ka = web.arg(String("k") + i);
    if (ka.length() == 0 || ka == "-1") continue;
    int kind = ka.toInt();
    if (kind < 0 || kind > NET_BOARD) { errors += "Network " + String(i + 1) + ": unknown type. "; continue; }
    NetProfile &p = next[i];
    profileDefaults(p, kind, SERVER_PORT);
    String s = web.arg(String("s") + i), w = web.arg(String("w") + i), h = web.arg(String("h") + i), o = web.arg(String("o") + i);
    s.trim(); h.trim(); o.trim();
    if (s.length() > 32 || w.length() > 63 || h.length() > 63 || o.length() > 5) { errors += "Network " + String(i + 1) + ": something is too long. "; p.used = false; continue; }
    if (kind == NET_BOARD && !s.length()) snprintf(p.ssid, sizeof(p.ssid), "JazAI-Direct-%02X%02X", mac[4], mac[5]);
    else strlcpy(p.ssid, s.c_str(), sizeof(p.ssid));
    if (w.length()) strlcpy(p.pass, w.c_str(), sizeof(p.pass));
    else if (nets[i].used && !strcmp(nets[i].ssid, p.ssid)) strlcpy(p.pass, nets[i].pass, sizeof(p.pass));
    else if (kind == NET_BOARD) snprintf(p.pass, sizeof(p.pass), "%08u", (unsigned)(esp_random() % 100000000));
    if (h.length()) strlcpy(p.host, h.c_str(), sizeof(p.host));
    else if (kind == NET_HOME) strlcpy(p.host, "auto", sizeof(p.host));   // the board finds JazAI on the network by itself
    if (o.length()) p.port = (uint16_t)o.toInt();
    if (!profileOk(p)) {
      errors += "Network " + String(i + 1) + " (" + kindName(kind) + "): check the Wi-Fi name, the password (8 characters or more), the PC address and the port (" +
                (p.tls ? "1-65535" : "1024-65535") + "). ";
      p.used = false;
      continue;
    }
    good++;
  }
  if (!good || errors.length()) {
    web.send(400, "text/html", portalPage(errors.length() ? errors : "Add at least one network."));
    return;
  }
  memcpy(nets, next, sizeof(nets));
  String m = web.arg("mode");
  int mi = m.toInt();
  autoMode = (m == "auto" || mi < 0 || mi >= MAX_NETS || !nets[mi].used);
  curNet = autoMode ? max(0, nextProfile(nets, MAX_NETS, -1)) : mi;
  saveNets();
  web.send(200, "text/html", "<body style='font-family:sans-serif'><h3>Saved.</h3><p>The board is restarting. You can close this page.");
  delay(800);
  ESP.restart();
}

uint32_t portalUsedAt = 0;

// The setup page was opened on a board that already works and then forgotten: go back to work.
void portalTick(uint32_t now) {
  if (!usedCount(nets, MAX_NETS) || WiFi.softAPgetStationNum() > 0) portalUsedAt = now;
  else if ((int32_t)(now - portalUsedAt) > PORTAL_CLOSE_MS) ESP.restart();
}

void startPortal() {
  mode = MODE_PORTAL;
  portalUsedAt = millis();
  settingsOpen = false;
  wsDrop();
  uint8_t mac[6];
  WiFi.macAddress(mac);
  snprintf(apName, sizeof(apName), "JazAI-Setup-%02X%02X", mac[4], mac[5]);
  snprintf(apPass, sizeof(apPass), "%08u", (unsigned)(esp_random() % 100000000));
  WiFi.mode(WIFI_AP);
  WiFi.softAP(apName, apPass);
  web.on("/", HTTP_GET, []() { web.send(200, "text/html", portalPage()); });
  web.on("/save", HTTP_POST, portalSave);
  web.begin();
}
