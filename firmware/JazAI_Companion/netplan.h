#pragma once
// The board's list of networks and the rules for choosing between them. Plain C++ with no Arduino calls, so it is
// compiled and tested on a computer (tests/test_firmware_network.py).
//
// A "network" is a Wi-Fi name plus where JazAI lives on it:
//   HOME        your usual Wi-Fi; JazAI is the PC's address on it (for example 192.168.1.20)
//   PC hotspot  the Windows Mobile Hotspot of the PC itself (needs no router and no phone); the PC is 192.168.137.1
//   PHONE       an iPhone or Android hotspot (cellular data). The PC is reached through an internet address you
//               set up with Tailscale Funnel (a secure wss:// address, port 443)
//   BOARD       the board makes its own Wi-Fi and the PC joins it; the PC is the first device to join (192.168.4.2)

#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <ctype.h>

#define MAX_NETS 4

enum NetKind { NET_HOME = 0, NET_PC_HOTSPOT = 1, NET_PHONE = 2, NET_BOARD = 3 };

struct NetProfile {
  bool used;
  uint8_t kind;
  bool tls;                  // wss:// (only the PHONE kind uses it)
  uint16_t port;
  char ssid[33];
  char pass[65];
  char host[64];             // the PC: an address like 192.168.1.20, or a name like pc.tailnet.ts.net
};

static inline const char *kindName(int kind) {
  switch (kind) {
    case NET_HOME: return "Home Wi-Fi";
    case NET_PC_HOTSPOT: return "PC hotspot";
    case NET_PHONE: return "Phone hotspot";
    case NET_BOARD: return "Board Wi-Fi";
  }
  return "Network";
}

static inline const char *defaultHost(int kind) {
  switch (kind) {
    case NET_PC_HOTSPOT: return "192.168.137.1";   // Windows Mobile Hotspot gives the PC this address
    case NET_BOARD: return "192.168.4.2";          // the first device to join the board's own Wi-Fi
  }
  return "";
}

static inline uint16_t defaultPort(int kind, uint16_t lanPort) { return kind == NET_PHONE ? 443 : lanPort; }

// Only the phone hotspot path goes over the open internet, so only it is encrypted and checked.
static inline bool kindUsesTls(int kind) { return kind == NET_PHONE; }

static inline bool portOk(long port, bool tls) { return tls ? (port >= 1 && port <= 65535) : (port >= 1024 && port <= 65535); }

// The PC's address: letters, digits, dots and dashes only (no spaces, slashes, colons or scheme).
static inline bool hostOk(const char *host) {
  size_t n = strlen(host);
  if (n == 0 || n > 63) return false;
  for (size_t i = 0; i < n; i++) {
    char c = host[i];
    if (!(isalnum((unsigned char)c) || c == '.' || c == '-')) return false;
  }
  return host[0] != '.' && host[0] != '-' && host[n - 1] != '.' && host[n - 1] != '-' && !strstr(host, "..");
}

static inline bool ssidOk(const char *ssid) { size_t n = strlen(ssid); return n >= 1 && n <= 32; }

// WPA2 passwords are 8-63 characters; an open network has none.
static inline bool passOk(const char *pass) { size_t n = strlen(pass); return n == 0 || (n >= 8 && n <= 63); }

static inline void profileDefaults(NetProfile &p, int kind, uint16_t lanPort) {
  memset(&p, 0, sizeof(p));
  p.used = true;
  p.kind = (uint8_t)kind;
  p.tls = kindUsesTls(kind);
  p.port = defaultPort(kind, lanPort);
  strncpy(p.host, defaultHost(kind), sizeof(p.host) - 1);
}

static inline bool profileOk(const NetProfile &p) {
  if (!p.used || p.kind > NET_BOARD) return false;
  if (!ssidOk(p.ssid) || !passOk(p.pass) || !hostOk(p.host)) return false;
  if (p.tls != kindUsesTls(p.kind)) return false;
  return portOk(p.port, p.tls);
}

// Where the board is relative to the saved list: how many usable networks there are.
static inline int usedCount(const NetProfile *list, int n) {
  int c = 0;
  for (int i = 0; i < n; i++) if (list[i].used) c++;
  return c;
}

// The next saved network after `from` (wrapping), or -1 when there is nothing else to try.
static inline int nextProfile(const NetProfile *list, int n, int from) {
  for (int step = 1; step <= n; step++) {
    int i = ((from < 0 ? -1 : from) + step) % n;
    if (list[i].used && i != from) return i;
  }
  return -1;
}

// ------------------------------------------------------------------ "Check access point"
// One test result per saved network.
struct ApResult {
  int8_t profile;            // index in the list
  bool tried;                // the board tried to join it
  bool seen;                 // it showed up in the Wi-Fi scan
  bool joined;               // the board joined the Wi-Fi
  bool reached;              // and JazAI answered on the PC address
  int rssi;                  // dBm, 0 when not seen
  int joinMs;                // time to join
  int answerMs;              // time for JazAI to answer the connection
  int score;                 // -1 when it cannot be used
};

// Signal: -50 dBm or better is full marks, -90 or worse is nothing.
static inline int rssiPoints(int rssi) {
  if (rssi == 0) return 0;
  if (rssi >= -50) return 50;
  if (rssi <= -90) return 0;
  return (rssi + 90) * 50 / 40;
}

// How fast JazAI answered: 40 points at 40 ms or less, nothing at 1500 ms or more.
static inline int answerPoints(int ms) {
  if (ms <= 40) return 40;
  if (ms >= 1500) return 0;
  return (1500 - ms) * 40 / 1460;
}

// Nearby and free beats far away and metered: a phone hotspot is cellular data, so it is the last choice.
static inline int kindBonus(int kind) {
  switch (kind) {
    case NET_HOME: return 12;
    case NET_PC_HOTSPOT: return 10;
    case NET_BOARD: return 6;
  }
  return 0;
}

static inline int scoreResult(const ApResult &r, int kind) {
  if (!r.tried || !r.seen || !r.joined || !r.reached) return -1;
  return rssiPoints(r.rssi) + answerPoints(r.answerMs) + kindBonus(kind);
}

// Index (into results) of the best usable network; ties go to the earlier one. -1 when none can be used.
static inline int pickBest(const ApResult *results, int n) {
  int best = -1;
  for (int i = 0; i < n; i++) {
    if (results[i].score < 0) continue;
    if (best < 0 || results[i].score > results[best].score) best = i;
  }
  return best;
}

static inline const char *signalWord(int rssi) {
  if (rssi == 0) return "not found";
  if (rssi >= -60) return "strong";
  if (rssi >= -72) return "good";
  if (rssi >= -82) return "weak";
  return "very weak";
}

// Why a result cannot be used, in a few words that fit a row.
static inline const char *whyNot(const ApResult &r) {
  if (!r.tried) return "not tested";
  if (!r.seen) return "not in range";
  if (!r.joined) return "could not join";
  if (!r.reached) return "JazAI not found";
  return "";
}

// ------------------------------------------------------------------ the page's port stepper
static inline long stepPort(long port, int direction, bool tls, int stride) {
  long next = port + (long)direction * stride;
  long low = tls ? 1 : 1024;
  if (next < low) next = low;
  if (next > 65535) next = 65535;
  return next;
}
