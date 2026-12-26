#pragma once
// The USB serial protocol between the board and the JazAI DevTool on the PC, and the rules for finding JazAI on the
// local network. Plain C++ (plus ArduinoJson) with no Arduino calls, so it is compiled and tested on a computer.
//
// Lines the PC sends:      {"cmd":"status","id":7}          one JSON object per line
// Lines the board sends:   @{"id":7,"ok":true,...}           an answer to a command
//                          @{"ev":"state",...}               an event the board raises by itself
//                          anything else                     the ordinary log text
// Commands only arrive over the USB cable, so whoever can send them already holds the board in their hand.

#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <ArduinoJson.h>
#include "netplan.h"

#define DEV_PROTO 1
#define DEV_LINE_MAX 400            // the longest command line (a network entry is about 250 characters)
#define DISCOVERY_PORT 3922         // UDP port JazAI listens on, on the local network, to say "I am here"

// ------------------------------------------------------------------ finding JazAI on the local network
// The board broadcasts DISCOVER_REQUEST; JazAI (when "Allow devices on my network" is on) answers "JAZAI-HERE 1 <port>".
// The answer's sender address is the PC. Nothing secret travels either way.
static const char DISCOVER_REQUEST[] = "JAZAI-DISCOVER 1";

static inline bool parseDiscoveryReply(const char *s, size_t n, uint16_t &port) {
  static const char head[] = "JAZAI-HERE 1 ";
  size_t h = sizeof(head) - 1;
  if (n <= h || n > h + 5 || strncmp(s, head, h) != 0) return false;
  long v = 0;
  for (size_t i = h; i < n; i++) {
    if (s[i] < '0' || s[i] > '9') return false;
    v = v * 10 + (s[i] - '0');
  }
  if (v < 1024 || v > 65535) return false;
  port = (uint16_t)v;
  return true;
}

// ------------------------------------------------------------------ commands
enum DevCmd {
  DC_NONE, DC_HELLO, DC_INFO, DC_STATUS, DC_I2C, DC_NETS, DC_NET_SET, DC_NET_CLEAR, DC_MODE, DC_SCAN, DC_CHECK,
  DC_DISCOVER, DC_TOUCH, DC_PINS, DC_UI, DC_STREAM, DC_REBOOT, DC_FORGET, DC_FACTORY,
  DC_LAYOUT, DC_SD, DC_IDLE, DC_POWER
};

struct DevName { const char *name; DevCmd cmd; };

static const DevName DEV_COMMANDS[] = {
  {"hello", DC_HELLO}, {"info", DC_INFO}, {"status", DC_STATUS}, {"i2c", DC_I2C}, {"nets", DC_NETS},
  {"net_set", DC_NET_SET}, {"net_clear", DC_NET_CLEAR}, {"mode", DC_MODE}, {"scan", DC_SCAN}, {"check", DC_CHECK},
  {"discover", DC_DISCOVER}, {"touch", DC_TOUCH}, {"pins", DC_PINS}, {"ui", DC_UI}, {"stream", DC_STREAM},
  {"reboot", DC_REBOOT}, {"forget_pairing", DC_FORGET}, {"factory_reset", DC_FACTORY},
  {"layout", DC_LAYOUT}, {"sd", DC_SD}, {"idle", DC_IDLE}, {"power", DC_POWER},
};
#define DEV_COMMAND_COUNT (sizeof(DEV_COMMANDS) / sizeof(DEV_COMMANDS[0]))

static inline DevCmd devLookup(const char *name) {
  if (!name) return DC_NONE;
  for (size_t i = 0; i < DEV_COMMAND_COUNT; i++) if (!strcmp(name, DEV_COMMANDS[i].name)) return DEV_COMMANDS[i].cmd;
  return DC_NONE;
}

// ------------------------------------------------------------------ reading lines from the cable
struct DevLine {
  char buf[DEV_LINE_MAX];
  size_t n = 0;
  bool skipping = false;        // the current line was too long: ignore the rest of it
  bool overflow = false;        // set when such a line ended; the caller reports it once and clears it

  // Feed one character. Returns true when a whole line is ready in buf (null-terminated, valid until the next feed).
  bool feed(char c) {
    if (c == '\r') return false;
    if (c == '\n') {
      bool ok = !skipping && n > 0;
      if (skipping) overflow = true;
      buf[n] = 0;
      skipping = false;
      n = 0;
      return ok;
    }
    if (skipping) return false;
    if (n + 1 >= sizeof(buf)) { skipping = true; n = 0; return false; }
    buf[n++] = c;
    return false;
  }
};

// ------------------------------------------------------------------ saving a network from the PC
static inline int devKindFromName(const char *s) {
  if (!strcmp(s, "home")) return NET_HOME;
  if (!strcmp(s, "pc_hotspot")) return NET_PC_HOTSPOT;
  if (!strcmp(s, "phone")) return NET_PHONE;
  if (!strcmp(s, "board")) return NET_BOARD;
  return -1;
}

static inline bool devCopy(char *dst, size_t size, const char *src) {
  size_t n = strlen(src);
  if (n >= size) return false;
  memcpy(dst, src, n + 1);
  return true;
}

// Reads {"slot":0,"kind":"home","ssid":"..","pass":"..","host":"auto","port":3920} into p. Returns nullptr when it is
// fine, otherwise a short reason. A Home Wi-Fi without a host means "find JazAI by itself" ("auto").
static inline const char *devParseNetSet(JsonObjectConst o, int &slot, NetProfile &p, uint16_t lanPort) {
  slot = o["slot"] | -1;
  if (slot < 0 || slot >= MAX_NETS) return "slot must be 0 to 3";
  int kind = -1;
  JsonVariantConst k = o["kind"];
  if (k.is<int>()) kind = k.as<int>();
  else if (k.is<const char *>()) kind = devKindFromName(k.as<const char *>());
  if (kind < 0 || kind > NET_BOARD) return "unknown kind";
  profileDefaults(p, kind, lanPort);
  if (kind == NET_HOME) strcpy(p.host, "auto");
  if (o["ssid"].is<const char *>() && !devCopy(p.ssid, sizeof(p.ssid), o["ssid"].as<const char *>())) return "ssid too long";
  if (o["pass"].is<const char *>() && !devCopy(p.pass, sizeof(p.pass), o["pass"].as<const char *>())) return "password too long";
  if (o["host"].is<const char *>() && o["host"].as<const char *>()[0] && !devCopy(p.host, sizeof(p.host), o["host"].as<const char *>())) return "host too long";
  if (o["port"].is<int>()) { long v = o["port"].as<long>(); if (v < 1 || v > 65535) return "port out of range"; p.port = (uint16_t)v; }
  if (!profileOk(p)) return "check the Wi-Fi name, the password (8 to 63 characters), the PC address and the port";
  return nullptr;
}

static inline const char *devResetName(int reason) {
  switch (reason) {
    case 1: return "power on";
    case 3: return "software restart";
    case 4: return "panic (crash)";
    case 5: return "interrupt watchdog";
    case 6: return "task watchdog";
    case 7: return "other watchdog";
    case 8: return "deep sleep wake";
    case 9: return "brownout (power dipped)";
    case 10: return "SDIO reset";
    case 11: return "USB reset";
    case 12: return "JTAG reset";
    case 13: return "eFuse error";
    case 14: return "power glitch";
    case 15: return "CPU lockup";
  }
  return "unknown";
}
