#pragma once
// USB serial console for the JazAI DevTool, and finding JazAI on the local network. Arduino-only glue; the rules and
// the parsing are in devproto.h (tested on a computer).
//
// Needs from the sketch and netsetup.h (all defined before this file is included): prefs, token, wsUp, paired,
// pairingShown, pairCode, status, mode, MODE_RUN, MODE_PORTAL, settingsOpen, touchOk, touchX, touchY, gesture, nets,
// curNet, autoMode, apResults, apCount, apBest, apRunning, audioOk, wsDrop(), saveNets(), runApCheck(),
// openSettings(), closeSettings(), setStatus(), everPaired.

#include <WiFiUdp.h>
#include "esp_system.h"
#include "devproto.h"

DevLine devLine;
bool devStream = true;
uint32_t devLastBeat = 0;
char discHost[40] = "";                 // JazAI's address as found on this network
uint16_t discPort = 0;
uint32_t lastDiscover = 0;
int hostFails = 0;                       // connection attempts to the PC that failed in a row

// ------------------------------------------------------------------ sending
static void devSend(JsonDocument &doc) {
  if (!Serial) return;                   // nobody is reading the cable
  static bool cutOff = false;            // the last line did not get out whole: end it first
  String json;
  serializeJson(doc, json);
  String line = String(cutOff ? "\n@" : "@") + json + "\n";     // one write, because each write can have to wait
  cutOff = Serial.write((const uint8_t *)line.c_str(), line.length()) != line.length();
}

static void devReply(int id, bool ok, const char *error = nullptr) {
  JsonDocument d;
  d["id"] = id;
  d["ok"] = ok;
  if (error) d["error"] = error;
  devSend(d);
}

// A short event raised by the board itself ("pair" with the code, "paired", "error" with the text, "discovered" ...).
void devEv(const char *ev, const char *text) {
  static char lastEv[16] = "", lastText[64] = "";
  static uint32_t lastAt = 0;
  uint32_t now = millis();
  if (!strcmp(lastEv, ev) && text && !strcmp(lastText, text) && now - lastAt < 10000) return;   // do not repeat the same news
  strlcpy(lastEv, ev, sizeof(lastEv));
  strlcpy(lastText, text ? text : "", sizeof(lastText));
  lastAt = now;
  sdLog(ev, text);
  JsonDocument d;
  d["ev"] = ev;
  if (text) d["text"] = text;
  d["t"] = now;
  devSend(d);
}

// ------------------------------------------------------------------ finding JazAI on this network
// Broadcasts a short question on the local network; JazAI answers with its port, and the sender is the PC.
bool discoverPc(char *host, size_t hostSize, uint16_t *port, uint32_t waitMs) {
  if (WiFi.status() != WL_CONNECTED) return false;
  WiFiUDP udp;
  if (!udp.begin(0)) return false;
  bool found = false;
  for (int attempt = 0; attempt < 2 && !found; attempt++) {
    IPAddress targets[2] = { WiFi.broadcastIP(), IPAddress(255, 255, 255, 255) };
    for (int i = 0; i < 2; i++) {
      udp.beginPacket(targets[i], DISCOVERY_PORT);
      udp.write((const uint8_t *)DISCOVER_REQUEST, strlen(DISCOVER_REQUEST));
      udp.endPacket();
    }
    uint32_t asked = millis();
    while (!found && millis() - asked < waitMs / 2) {
      int n = udp.parsePacket();
      if (n > 0) {
        char buf[32];
        int got = udp.read(buf, sizeof(buf) - 1);
        uint16_t p = 0;
        if (got > 0 && parseDiscoveryReply(buf, (size_t)got, p)) {
          String ip = udp.remoteIP().toString();
          if (ip.length() < hostSize) { strlcpy(host, ip.c_str(), hostSize); *port = p; found = true; }
        }
      } else delay(10);
    }
  }
  udp.stop();
  return found;
}

// Chooses the address to connect to for the current network. On a Home Wi-Fi whose PC address is "auto" (or whose
// saved address stopped answering) the board looks for JazAI by itself. Returns false when it must wait.
bool resolveTarget(NetProfile &t, uint32_t now) {
  bool isAuto = !strcmp(t.host, "auto");
  if (t.kind != NET_HOME || (!isAuto && hostFails < 2)) return true;
  if (discHost[0] && hostFails < 2) { strlcpy(t.host, discHost, sizeof(t.host)); t.port = discPort; return true; }
  if (lastDiscover && now - lastDiscover < 8000) return !isAuto;
  lastDiscover = now;
  setStatus("Looking for JazAI here");
  char h[40];
  uint16_t p = 0;
  if (discoverPc(h, sizeof(h), &p, 1000)) {
    strlcpy(discHost, h, sizeof(discHost));
    discPort = p;
    strlcpy(t.host, h, sizeof(t.host));
    t.port = p;
    hostFails = 0;
    devEv("discovered", h);
    return true;
  }
  return !isAuto;                        // no answer: use the saved address if there is one
}

// ------------------------------------------------------------------ describing the board
static const char *devModeName() { return mode == MODE_PORTAL ? "setup" : "run"; }

static void devFillState(JsonObject o) {
  o["up"] = millis() / 1000;
  o["mode"] = devModeName();
  o["wifi"] = (WiFi.status() == WL_CONNECTED);
  if (WiFi.status() == WL_CONNECTED) {
    o["ssid"] = WiFi.SSID();
    o["rssi"] = WiFi.RSSI();
    o["ip"] = WiFi.localIP().toString();
    o["ch"] = WiFi.channel();
  }
  o["ws"] = wsUp;
  o["paired"] = paired;
  if (pairingShown && pairCode[0]) o["code"] = pairCode;
  o["net"] = curNet;
  o["auto"] = autoMode;
  o["host"] = nets[curNet].host;
  o["port"] = nets[curNet].port;
  if (discHost[0]) o["found"] = discHost;
  o["fails"] = hostFails;
  o["text"] = status;
  o["settings"] = settingsOpen;
  o["touch"] = touchOk;
  o["layout"] = layoutName(layoutNow);
  o["idle"] = idleName(idleKind);
  o["asleep"] = dimmed;
  o["dark"] = screenOff;
  o["brightness"] = brightPercent;
  o["saving"] = saving;
  if (power.ok) { o["battery"] = power.percent; o["charging"] = power.charging; o["usb"] = power.usb; }
  if (HAS_SD) { o["sd"] = sdInfo.present; if (sdInfo.present) o["sd_free_mb"] = sdInfo.freeMb; }
  o["heap"] = ESP.getFreeHeap();
  o["psram"] = ESP.getFreePsram();
}

static void devScanI2c(JsonArray out) {
  for (uint8_t a = 0x08; a < 0x78; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) out.add(a);
  }
}

// ------------------------------------------------------------------ running one command
static void devHandle(const char *line) {
  JsonDocument in;
  if (deserializeJson(in, line)) { devReply(0, false, "not valid JSON"); return; }
  int id = in["id"] | 0;
  const char *name = in["cmd"] | "";
  DevCmd cmd = devLookup(name);
  if (cmd == DC_NONE) { devReply(id, false, "unknown command"); return; }
  JsonDocument out;
  out["id"] = id;
  out["ok"] = true;
  switch (cmd) {
    case DC_HELLO: {
      out["fw"] = "JazAI-Companion";
      out["device"] = DEVICE_NAME;
      out["board"] = BOARD_NAME;
      out["board_id"] = JAZAI_BOARD;
      out["proto"] = DEV_PROTO;
      out["build"] = __DATE__ " " __TIME__;
      JsonArray c = out["commands"].to<JsonArray>();
      for (size_t i = 0; i < DEV_COMMAND_COUNT; i++) c.add(DEV_COMMANDS[i].name);
      break;
    }
    case DC_INFO: {
      out["chip"] = ESP.getChipModel();
      out["rev"] = ESP.getChipRevision();
      out["cores"] = ESP.getChipCores();
      out["mhz"] = ESP.getCpuFreqMHz();
      out["flash"] = ESP.getFlashChipSize();
      out["psram"] = ESP.getPsramSize();
      out["heap"] = ESP.getHeapSize();
      out["mac"] = WiFi.macAddress();
      char core[24];
      snprintf(core, sizeof(core), "%d.%d.%d", ESP_ARDUINO_VERSION_MAJOR, ESP_ARDUINO_VERSION_MINOR, ESP_ARDUINO_VERSION_PATCH);
      out["core"] = core;
      out["idf"] = ESP.getSdkVersion();
      out["reset"] = devResetName((int)esp_reset_reason());
      out["reset_code"] = (int)esp_reset_reason();
      out["audio"] = audioOk;
      out["board"] = BOARD_NAME;
      out["screen"] = String(LCD_WIDTH) + "x" + String(LCD_HEIGHT);
      break;
    }
    case DC_STATUS: {
      devFillState(out.as<JsonObject>());
      break;
    }
    case DC_I2C: devScanI2c(out["found"].to<JsonArray>()); break;
    case DC_NETS: {
      JsonArray a = out["nets"].to<JsonArray>();
      for (int i = 0; i < MAX_NETS; i++) {
        JsonObject o = a.add<JsonObject>();
        o["slot"] = i;
        o["used"] = nets[i].used;
        if (!nets[i].used) continue;
        o["kind"] = nets[i].kind;
        o["kind_name"] = kindName(nets[i].kind);
        o["ssid"] = nets[i].ssid;
        o["host"] = nets[i].host;
        o["port"] = nets[i].port;
        o["pass_set"] = nets[i].pass[0] != 0;      // the password itself is never sent back
      }
      out["current"] = curNet;
      out["auto"] = autoMode;
      break;
    }
    case DC_NET_SET: {
      int slot = -1;
      NetProfile p;
      const char *why = devParseNetSet(in.as<JsonObjectConst>(), slot, p, SERVER_PORT);
      if (why) { devReply(id, false, why); return; }
      nets[slot] = p;
      saveNets();
      out["slot"] = slot;
      out["host"] = p.host;
      out["port"] = p.port;
      break;
    }
    case DC_NET_CLEAR: {
      int slot = in["slot"] | -1;
      if (slot < 0 || slot >= MAX_NETS) { devReply(id, false, "slot must be 0 to 3"); return; }
      memset(&nets[slot], 0, sizeof(nets[slot]));
      saveNets();
      break;
    }
    case DC_MODE: {
      if (in["value"].is<const char *>() && !strcmp(in["value"].as<const char *>(), "auto")) autoMode = true;
      else if (in["value"].is<int>() && in["value"].as<int>() >= 0 && in["value"].as<int>() < MAX_NETS && nets[in["value"].as<int>()].used) {
        autoMode = false;
        curNet = in["value"].as<int>();
      } else { devReply(id, false, "value must be \"auto\" or the slot of a saved network"); return; }
      saveNets();
      break;
    }
    case DC_SCAN: {
      if (mode != MODE_RUN || apRunning) { devReply(id, false, "not available now"); return; }
      int n = WiFi.scanNetworks(false, true);
      if (n < 0) { devReply(id, false, "scan failed"); return; }
      JsonArray a = out["aps"].to<JsonArray>();
      for (int i = 0; i < n && i < 20; i++) {
        JsonObject o = a.add<JsonObject>();
        o["ssid"] = WiFi.SSID(i);
        o["rssi"] = WiFi.RSSI(i);
        o["ch"] = WiFi.channel(i);
        o["open"] = (WiFi.encryptionType(i) == WIFI_AUTH_OPEN);
      }
      WiFi.scanDelete();
      break;
    }
    case DC_CHECK: {
      if (mode != MODE_RUN || apRunning) { devReply(id, false, "not available now"); return; }
      runApCheck();
      JsonArray a = out["results"].to<JsonArray>();
      for (int i = 0; i < apCount; i++) {
        JsonObject o = a.add<JsonObject>();
        o["slot"] = apResults[i].profile;
        o["seen"] = apResults[i].seen;
        o["joined"] = apResults[i].joined;
        o["reached"] = apResults[i].reached;
        o["rssi"] = apResults[i].rssi;
        o["join_ms"] = apResults[i].joinMs;
        o["answer_ms"] = apResults[i].answerMs;
        o["score"] = apResults[i].score;
      }
      out["best"] = apBest >= 0 ? (int)apResults[apBest].profile : -1;
      break;
    }
    case DC_DISCOVER: {
      char h[40];
      uint16_t p = 0;
      uint32_t t0 = millis();
      bool ok = discoverPc(h, sizeof(h), &p, 1500);
      out["found"] = ok;
      if (ok) { out["host"] = h; out["port"] = p; }
      out["ms"] = millis() - t0;
      break;
    }
    case DC_TOUCH: {
      out["ready"] = touchOk;
      out["chip"] = touchName;
      out["addr"] = touchAddr;
      out["x"] = touchX;
      out["y"] = touchY;
      out["down"] = gesture.down;
      break;
    }
    case DC_PINS: {
      out["lcd_cs"] = LCD_CS; out["lcd_clk"] = LCD_SCLK; out["lcd_reset"] = LCD_RESET;
      out["i2c_sda"] = IIC_SDA; out["i2c_scl"] = IIC_SCL;
      out["tp_int"] = TP_INT; out["tp_rst"] = TP_RST;
      out["i2s_mck"] = I2S_MCK_IO; out["i2s_bck"] = I2S_BCK_IO; out["i2s_ws"] = I2S_WS_IO;
      out["i2s_di"] = I2S_DI_IO; out["i2s_do"] = I2S_DO_IO; out["pa"] = PA_PIN; out["button"] = BUTTON_PIN;
      break;
    }
    case DC_UI: {
      const char *a = in["action"] | "";
      if (!strcmp(a, "settings")) openSettings();
      else if (!strcmp(a, "close")) closeSettings();
      else { devReply(id, false, "action must be settings or close"); return; }
      break;
    }
    case DC_STREAM: devStream = in["on"] | true; break;
    case DC_REBOOT: devSend(out); Serial.flush(); delay(150); ESP.restart(); return;
    case DC_FORGET:
      token = ""; prefs.remove("token");
      wsDrop(); paired = false; everPaired = false;
      break;
    case DC_FACTORY: {
      if (strcmp(in["confirm"] | "", "ERASE")) { devReply(id, false, "send \"confirm\":\"ERASE\" to wipe the saved settings"); return; }
      prefs.clear();
      devSend(out); Serial.flush(); delay(150); ESP.restart(); return;
    }
    case DC_LAYOUT: {
      if (in["to"].is<const char *>()) {
        int i = layoutFromName(in["to"].as<const char *>());
        if (i < 0) { devReply(id, false, "to must be face, clock, status or words"); return; }
        setLayout(i);
      }
      out["layout"] = layoutName(layoutNow);
      break;
    }
    case DC_IDLE: {                                       // {"to":"dream"} chooses, {"show":true} shows it now
      if (in["to"].is<const char *>()) {
        int i = idleFromName(in["to"].as<const char *>());
        if (i < 0) { devReply(id, false, "to must be dream, orbit, clock or off"); return; }
        setIdle(i);
      }
      if (in["show"] | false) restNow();
      out["idle"] = idleName(idleKind);
      break;
    }
    case DC_POWER: {                                      // {"brightness":60,"saver":"auto"}; without them it only answers
      if (!in["saver"].isNull()) {
        int i = saverFromName(in["saver"].as<const char *>());
        if (i < 0) { devReply(id, false, "saver must be auto, always or off"); return; }
        setSaver(i);
      }
      if (!in["brightness"].isNull()) {
        int b = in["brightness"] | 0;
        if (b < 10 || b > 100) { devReply(id, false, "brightness must be 10 to 100"); return; }
        setBrightnessPercent(b);
      }
      saverTick(millis());                                // so that the answer shows what you just chose
      out["brightness"] = brightPercent;
      out["saver"] = saverName(saverKind);
      out["saving"] = saving;
      out["on_battery"] = onBattery(power);
      if (power.ok) out["battery"] = power.percent;
      out["cpu_mhz"] = getCpuFrequencyMhz();
      out["cpu_plan"] = plan.cpuMhz;
      out["wifi_naps"] = radioNapping;
      out["amp"] = ampOn;
      out["screen"] = screenOff ? "dark" : dimmed ? "idle" : "on";
      out["idle_after_s"] = plan.idleAfter / 1000;
      out["dark_after_s"] = plan.darkAfter / 1000;
      break;
    }
    case DC_SD: {
      out["slot"] = (bool)HAS_SD;
      if (!HAS_SD) break;
      bool in_ = sdMount();
      out["card"] = in_;
      if (!in_) break;
      const char *why = sdSelfTest();
      out["test"] = why ? why : "ok";
      out["total_mb"] = sdInfo.totalMb;
      out["free_mb"] = sdInfo.freeMb;
      break;
    }
    default: break;
  }
  devSend(out);
}

// Call every pass of loop() (also while the setup page is showing).
void devSerialTick(uint32_t now) {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (devLine.feed(c) && devLine.buf[0] == '{') devHandle(devLine.buf);
    if (devLine.overflow) { devLine.overflow = false; devReply(0, false, "line too long"); }
  }
  if (devStream && now - devLastBeat >= 5000) {
    devLastBeat = now;
    if (Serial) {
      JsonDocument d;
      d["ev"] = "state";
      devFillState(d.to<JsonObject>());
      devSend(d);
    }
  }
}
