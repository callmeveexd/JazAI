// Runs the sketch's own connection code (cut out of JazAI_Companion.ino by tests/test_firmware_link.py into link_code.h)
// against a pretend PC, with a pretend clock: waiting costs no real time, but it is counted.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <string>
#include <vector>
#include <ArduinoJson.h>
#include "netplan.h"
#define ARDUINOJSON_ENABLE_ARDUINO_STRING 0
using std::min; using std::max;

static int failures = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)

// ------------------------------------------------------------------ the pretend board
static uint32_t clockMs = 1000;
static uint32_t millis() { return clockMs; }
static void delay(uint32_t ms) { clockMs += ms; }
static uint32_t esp_random() { return (uint32_t)rand(); }
static void esp_fill_random(void *p, size_t n) { memset(p, 0x5A, n); }
#define strlcpy(d, s, n) snprintf(d, n, "%s", s)

struct PretendPc {
  std::string in, sent;                        // what the PC has sent, what the board has sent
  size_t at = 0;
  bool up = false, stalled = false;
  std::vector<size_t> records;                 // a secure connection: where its pieces end. A new one is only opened when the last one is used up.
  int connected() { return up; }
  int available() {
    for (size_t end : records) if (up && end > at) return (int)(end - at);
    return up ? (int)std::min<size_t>(in.size() - at, 5760) : 0;                         // the board's receive window
  }
  int read(uint8_t *b, size_t n) { n = std::min<size_t>(n, available()); memcpy(b, in.data() + at, n); at += n; return (int)n; }
  size_t write(const uint8_t *b, size_t n) {
    if (!up) return 0;
    if (stalled) { clockMs += 10000; return 0; }          // what NetworkClient::write does when the send buffer is full
    sent.append((const char *)b, n);
    return n;
  }
  int fd() { return up ? 3 : -1; }
  void stop() { up = false; }
};
static PretendPc plainNet, tlsNet;
static PretendPc *netp = &plainNet;
#define net (*netp)
struct fd_set_ { int x; };
#undef FD_ZERO
#undef FD_SET
#define fd_set fd_set_
#define FD_ZERO(s) ((s)->x = 0)
#define FD_SET(f, s) ((s)->x = (f))
struct timeval_ { long tv_sec, tv_usec; };
#define timeval timeval_
static int select_(int, void *, fd_set *, void *, timeval *tv) { if (!plainNet.stalled) return 1; clockMs += tv->tv_sec * 1000 + tv->tv_usec / 1000; return 0; }
#define select select_
typedef long suseconds_t_;
#define suseconds_t suseconds_t_

// speech: a buffer that empties at 16 kHz (the sound task of the real board)
static bool playing = false, audioOk = true;
static size_t queued = 0;
static uint32_t drainedAt = 0;
static uint32_t gaps = 0;
static void drain() { size_t n = (size_t)(clockMs - drainedAt) * 32; drainedAt = clockMs; if (playing && queued && n > queued) gaps++; queued -= n > queued ? queued : n; }
static bool soundRoom() { drain(); return !playing || 24000 - queued >= 16400; }
static size_t pieces = 0;
static void playChunk(const uint8_t *, size_t len, int rate) {
  drain(); pieces++;
  size_t bytes = (size_t)(len / 2 * 16000.0 / rate) * 2;
  if (queued + bytes > 24000) { clockMs += (uint32_t)((queued + bytes - 24000) / 32); drain(); }
  queued += bytes;
}

// the rest of the sketch, as little as the connection code needs
enum { FACE_IDLE };
enum { MODE_PORTAL, MODE_RUN };
static int face = 0, mode = MODE_RUN;
static bool wsUp = false, paired = false, pairingShown = false, listening = false, settingsOpen = false, lastButton = true;
static uint32_t helloAt = 0, lastPing = 0, lastTry = 0, heardAt = 0, netFailSince = 0, panelWakingAt = 0, pageTouchedAt = 0;
static int hostFails = 0, tries = 0, curNet = 0;
static char caption[80] = "", replyText[220] = "";
static NetProfile nets[MAX_NETS];
static struct { uint32_t retryGap = 3000; } plan;
static struct { bool down = false; } gesture;
static int texts = 0;
static bool pcAnswers = true;
static std::string lastText;
static void onText(const uint8_t *p, size_t n) {
  texts++; lastText.assign((const char *)p, n);
  if (lastText.find("speak_start") != std::string::npos) playing = true;
  if (lastText.find("speak_end") != std::string::npos) playing = false;
}
static bool linkUp() { return true; }
static void netLinkDown(uint32_t) {}
static void setStatus(const char *) {}
static bool resolveTarget(NetProfile &, uint32_t) { return true; }
static bool wsConnectTo(const NetProfile &) { tries++; if (pcAnswers) plainNet.up = true; return pcAnswers; }
static void showError(const char *) {}
static void noteReachFail(uint32_t) {}
static void sendHello() { }
#include "config.h"
#include "link_code.h"                         // from the sketch

static std::string frame(int op, const std::string &body) {
  std::string f(1, (char)(0x80 | op));
  if (body.size() < 126) f += (char)body.size();
  else if (body.size() < 65536) { f += (char)126; f += (char)(body.size() >> 8); f += (char)(body.size() & 255); }
  else { f += (char)127; for (int i = 7; i >= 0; i--) f += (char)((uint64_t)body.size() >> (8 * i)); }
  return f + body;
}
static void fresh() {
  plainNet = PretendPc(); plainNet.up = true; netp = &plainNet;
  wsUp = paired = true; playing = listening = pairingShown = settingsOpen = false; lastButton = true; gesture.down = false;
  heardAt = lastPing = helloAt = clockMs; lastTry = 0; queued = 0; drainedAt = clockMs; gaps = 0; pieces = 0; texts = 0; tries = 0; panelWakingAt = 0;
}

int main() {
  uint32_t t0;
  // A long answer: 20 seconds of speech, and always more waiting to be read. The board must get back to its buttons and screen.
  fresh();
  plainNet.in = frame(1, "{\"rate\": 24000, \"type\": \"speak_start\"}");
  const size_t all = 20 * 48000 / 8192;
  for (size_t i = 0; i < all; i++) plainNet.in += frame(2, std::string(8192, 'a'));
  plainNet.in += frame(1, "{\"type\": \"speak_end\"}");
  uint32_t longest = 0, rounds = 0, began = clockMs;
  while (plainNet.at < plainNet.in.size() && rounds < 100000) {
    uint32_t t0 = clockMs;
    wsPoll();
    longest = max(longest, clockMs - t0);
    clockMs += 50;                             // drawing a picture
    rounds++;
  }
  CHECK(longest < 200);
  CHECK(rounds > 200);
  CHECK(pieces == all && !playing && gaps == 0);
  CHECK(clockMs - began < 21000);
  CHECK(wsUp);

  // A very long answer in writing does not end the connection; what comes after it still arrives.
  fresh();
  plainNet.in = frame(1, "{\"text\": \"" + std::string(30000, 'x') + "\", \"type\": \"reply\"}") + frame(1, "{\"type\": \"state\", \"value\": \"idle\"}")
              + frame(1, std::string(70000, 'y')) + frame(1, "{\"last\": 1}");
  for (int i = 0; i < 50; i++) wsPoll();
  CHECK(wsUp && plainNet.up);
  CHECK(texts == 2 && lastText == "{\"last\": 1}");
  plainNet.in += std::string("\x82\x7f\x01\x00\x00\x00\x00\x00\x00\x05hello", 15);        // a length no real message has
  wsPoll();
  CHECK(!wsUp);

  // The longest text the PC sends (8000 bytes of JSON) arrives whole, and "I am stopping" (close code 1001) ends the connection at once.
  fresh();
  const std::string most = "{\"text\": \"" + std::string(7970, 'x') + "\", \"type\": \"reply\"}";
  plainNet.in = frame(1, most) + frame(8, std::string("\x03\xe9stopping", 10)) + frame(1, "{\"never\": 1}");
  playing = paired = true; listening = true;
  t0 = clockMs;
  netTick();
  CHECK(texts == 1 && lastText == most);
  CHECK(!wsUp && !paired && !plainNet.up && !playing && !listening && face == FACE_IDLE);
  CHECK(clockMs - t0 < 100);
  clockMs += 5000; netTick();
  CHECK(tries == 1 && wsUp);                   // and it tries again by itself

  // The PC went to sleep: it never says goodbye, and it answers nothing any more.
  fresh();
  t0 = clockMs;
  while (wsUp && clockMs - t0 < 3600000) { netTick(); clockMs += 50; }
  CHECK(clockMs - t0 < 60000);
  // ... but a PC that answers keeps the connection
  fresh();
  t0 = clockMs;
  while (wsUp && clockMs - t0 < 600000) { if ((clockMs - t0) % 20000 < 50) plainNet.in += frame(9, ""); netTick(); clockMs += 50; }
  CHECK(wsUp);
  CHECK(!plainNet.sent.empty());

  // Waiting for the code to be typed in. JazAI answers no pings before that, and sends its own only after 20 s in which it
  // heard nothing (the rule of its web library). The code on the screen must stay the same for the whole five minutes.
  fresh();
  paired = false; pairingShown = true;
  t0 = clockMs;
  uint32_t pcHeard = clockMs, pcPinged = clockMs;
  for (size_t was = 0; wsUp && clockMs - t0 < 300000; clockMs += 50) {
    if (plainNet.sent.size() != was) { was = plainNet.sent.size(); pcHeard = clockMs; }
    if (clockMs - pcHeard >= 20000 && clockMs - pcPinged >= 20000) { pcPinged = clockMs; plainNet.in += frame(9, ""); }
    netTick();
    if (pcPinged > pcHeard && clockMs - pcPinged > 10000) plainNet.up = false;             // it gives up when the ping is not answered
  }
  CHECK(wsUp && tries == 0);

  // The phone path: a piece of the encrypted stream can end after the first byte of a message.
  fresh();
  plainNet.in = frame(1, "{\"a\": 1}") + frame(1, "{\"b\": 2}");
  plainNet.records = {frame(1, "{\"a\": 1}").size() + 1, plainNet.in.size()};
  for (int i = 0; i < 10; i++) { netTick(); clockMs += 50; }
  CHECK(wsUp && texts == 2 && lastText == "{\"b\": 2}");

  // Talking to a PC that has gone: the send buffer is full. One short wait, then the connection is given up.
  fresh();
  plainNet.stalled = true; listening = true;
  t0 = clockMs;
  uint8_t sound[1280] = {0};
  for (int i = 0; i < 20; i++) wsSend(2, sound, sizeof(sound));
  CHECK(clockMs - t0 <= 3000);
  CHECK(!wsUp && !listening);

  // Trying to reach the PC stops everything for a moment: not while the screen wakes up or a finger or button is down.
  fresh(); wsUp = paired = false; plainNet.up = false; pcAnswers = false;
  panelWakingAt = clockMs; netTick(); CHECK(tries == 0);
  panelWakingAt = 0; gesture.down = true; netTick(); CHECK(tries == 0);
  gesture.down = false; lastButton = false; netTick(); CHECK(tries == 0);
  lastButton = true; settingsOpen = true; pageTouchedAt = clockMs; netTick(); CHECK(tries == 0);
  clockMs += 5000; netTick(); CHECK(tries == 1);
  settingsOpen = false; clockMs += 5000; netTick(); CHECK(tries == 2);
  pcAnswers = true;

  // Times that have passed stay in the past, for as long as the board is on (the clock starts again after 49.7 days).
  uint32_t until = 5000, now = 4000;
  expire(until, now); CHECK(active(until, now));
  now = 6000; expire(until, now);
  bool ghost = false;
  for (uint64_t t = now; t < 6000000000ULL; t += 3600000) { expire(until, (uint32_t)t); ghost |= active(until, (uint32_t)t); }
  CHECK(!ghost);
  until = 0xFFFFFFF0u; now = 0xFFFFFF00u;
  expire(until, now); CHECK(active(until, now));
  now = 200; expire(until, now); CHECK(!active(until, now));

  // Rubbish from the network
  srand(1);
  for (int i = 0; i < 3000; i++) {
    fresh();
    int n = rand() % 400;
    for (int k = 0; k < n; k++) plainNet.in += (char)rand();
    if (i % 3 == 0) plainNet.in = frame(1 + rand() % 15, plainNet.in) + plainNet.in;
    for (int k = 0; k < 20 && wsUp; k++) { netTick(); clockMs += 50; }
  }

  if (failures) { printf("%d failures\n", failures); return 1; }
  printf("OK\n");
  return 0;
}
