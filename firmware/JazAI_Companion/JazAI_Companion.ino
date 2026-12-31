// JazAI companion firmware for two Waveshare boards: the round ESP32-S3-Touch-AMOLED-1.75C and the
// ESP32-S3-Touch-AMOLED-2.06 watch. One firmware file for both: it finds out at start-up which one it is on.
// The PC does the listening, thinking and speaking; this board is the face, microphone and speaker.
// Protocol: docs/companion.md in the JazAI repository.
//
// Setup is on the board: on first start it opens its own Wi-Fi "JazAI-Setup-xxxx" and a page at
// 192.168.4.1 where you enter your Wi-Fi and your PC's address. Hold BOOT when "JazAI" appears after power-on to reset.
// Press BOOT to start talking, press it again to stop (it also stops by itself when you go quiet).
// Touch the small gear at the bottom (or hold BOOT for two seconds, or say "hey jaz open settings") for the settings page.
// Swipe left or right for another home screen: Face, Clock, Status or Words.

#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WebServer.h>
#include <Preferences.h>
#include <WiFiClientSecure.h>
#include <sys/time.h>
#include <lwip/sockets.h>
#include "ESP_I2S.h"
#include "esp_check.h"
#include "esp_random.h"
#include "mbedtls/base64.h"
#include <ArduinoJson.h>
#include "Arduino_GFX_Library.h"
#include "pin_config.h"
#include "es8311.h"
#include "es7210.h"
#include "config.h"
#include "board_detect.h"

// ------------------------------------------------------------------ display
// Made in setup(), once the board is known.
Arduino_DataBus *bus = nullptr;
Arduino_CO5300 *panel = nullptr;
Arduino_Canvas *canvas = nullptr;
#include "pen.h"
PenT<Arduino_Canvas> pen(nullptr);
PenT<Arduino_Canvas> *gfx = &pen;      // everything is drawn through the pen (it can move and shrink a face)

int CX = 233;                         // the middle of the screen (set with the board)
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
#include "power.h"
#include "sdcard.h"
#include "netplan.h"
#include "tls_roots.h"
#include "devproto.h"

void devEv(const char *ev, const char *text);   // devserial.h: tells the DevTool on the USB cable

// ------------------------------------------------------------------ state
enum Mode { MODE_PORTAL, MODE_RUN };
enum Face { FACE_IDLE, FACE_LISTENING, FACE_THINKING, FACE_SPEAKING };

Mode mode = MODE_RUN;
Face face = FACE_IDLE;
Preferences prefs;
String wifiSsid, wifiPass, pcHost, token;

WiFiClient plainNet;               // plain connection: home Wi-Fi, PC hotspot, the board's own Wi-Fi
WiFiClientSecure tlsNet;           // encrypted connection: the phone hotspot path
Client *netp = &plainNet;
#define net (*netp)                // the connection in use (every net.xxx below goes through this)
int volumeSetting = SPEAKER_VOLUME;
es8311_handle_t codecHandle = nullptr;
bool wsUp = false;        // websocket handshake finished
bool paired = false;      // server said welcome
bool pairingShown = false;
char pairCode[8] = "";
char status[48] = "Starting";
char caption[80] = "";
char heardText[96] = "", replyText[220] = "";   // for the Words layout
int layoutNow = LAYOUT_FACE;
int idleKind = IDLE_SCREEN_DEFAULT;
uint32_t restedAt = 0, wokeAt = 0;   // when the idle screen began, and when it ended
FaceSpot idleSpot = {233.0f, 233.0f, 1.0f};           // where the face was on it
int brightPercent = BRIGHTNESS_DEFAULT;   // what you chose
int brightNow = 0;                        // what the panel has now, 0 - 255
int saverKind = SAVER_DEFAULT;
bool saving = false;                      // the battery saver is working now
PowerPlan plan = planFor(false, false, DOING_WORK, false);
bool panelAsleep = false;
uint32_t panelSleptAt = 0, panelWakingAt = 0;
bool radioNapping = false, ampOn = false;
bool clock24 = false;
bool clockSet = false;          // the PC has told us the time
int32_t utcOffset = 0;          // seconds between UTC and the PC's local time
bool screenOff = false;
char errorText[64] = "";
uint32_t errorUntil = 0;
uint32_t lastTry = 0, lastPing = 0, helloAt = 0, lastActivity = 0;
uint32_t heardAt = 0;         // when the PC last sent anything
bool dimmed = false;
bool everPaired = false;      // paired at least once since power-up: if the PC then goes away, show the offline face
uint32_t reminderUntil = 0, reminderAt = 0, happyUntil = 0;
char alertText[80] = "";

I2SClass i2s;
bool audioOk = false;
bool listening = false;
bool playing = false;
uint32_t listenStart = 0, quietSince = 0;
bool speechSeen = false;
float level = 0;          // 0..1, drives the mouth and the ring
uint32_t lastButtonChange = 0;
bool lastButton = true;

// portal
WebServer web(80);
char apName[24], apPass[12];

// The AMOLED panel itself sleeps while the screen is dark, so that it does not keep refreshing a black picture.
static void panelSleep() {
  panel->setBrightness(0);
  bus->sendCommand(CO5300_C_DISPOFF);
  bus->sendCommand(CO5300_C_SLPIN);
  panelAsleep = true;
  panelWakingAt = 0;
  panelSleptAt = millis();
}

static void panelWake() {
  uint32_t slept = millis() - panelSleptAt;
  if (slept < 120) delay(120 - slept);                             // the panel needs this long between falling asleep and waking
  bus->sendCommand(CO5300_C_SLPOUT);
  panelAsleep = false;
  panelWakingAt = millis() ? millis() : 1;
}

// False while the panel is still waking up (about an eighth of a second). Nothing waits for it, so talking starts at once.
static bool panelReady(uint32_t now) {
  if (!panelWakingAt) return true;
  if ((int32_t)(now - panelWakingAt) < 120) return false;
  panelWakingAt = 0;
  bus->sendCommand(CO5300_C_DISPON);
  panel->setBrightness(brightNow);
  return true;
}

static void wakeScreen() {
  lastActivity = millis();
  if (dimmed || screenOff) {
    if (screenOff) idleSpot = {LCD_WIDTH / 2.0f, LCD_HEIGHT / 2.0f, 0.1f};
    if (!paired) lastTry = 0;                                      // try to reach the PC at once
    dimmed = false; screenOff = false;
    brightNow = brightnessLevel(brightPercent, false);
    if (panelAsleep) panelWake();                                  // it lights up a moment later, in drawFrame()
    else if (!panelWakingAt) panel->setBrightness(brightNow);
    wokeAt = lastActivity ? lastActivity : 1;
  }
}

static void setStatus(const char *s) { strlcpy(status, s, sizeof(status)); }

// keep only characters the built-in font can draw
static void asciiCopy(char *dst, size_t size, const char *src) {
  size_t n = 0;
  for (; *src && n + 1 < size; src++) {
    unsigned char c = (unsigned char)*src;
    if (c >= 32 && c < 127) dst[n++] = c;
    else if (c == '\n' || c == '\t') dst[n++] = ' ';
    else if (c < 128) continue;
    else if ((c & 0xC0) != 0x80) dst[n++] = '?';   // one ? per multi-byte character
  }
  dst[n] = 0;
}

// ------------------------------------------------------------------ audio
// One full-duplex I2S bus at 16 kHz: ES7210 microphones in, ES8311 speaker out.
bool codecInit() {
  es8311_handle_t h = es8311_create(0, ES8311_ADDRRES_0);
  if (!h) return false;
  codecHandle = h;
  const es8311_clock_config_t clk = { false, false, true, 16000 * 256, 16000 };
  if (es8311_init(h, &clk, ES8311_RESOLUTION_16, ES8311_RESOLUTION_16) != ESP_OK) return false;
  if (es8311_sample_frequency_config(h, clk.mclk_frequency, clk.sample_frequency) != ESP_OK) return false;
  es8311_microphone_config(h, false);
  es8311_voice_volume_set(h, volumeSetting, NULL);
  return true;
}

bool micInit() {
  audio_hal_codec_config_t cfg = {
    .adc_input = AUDIO_HAL_ADC_INPUT_ALL,
    .codec_mode = AUDIO_HAL_CODEC_MODE_ENCODE,
    .i2s_iface = { .mode = AUDIO_HAL_MODE_SLAVE, .fmt = AUDIO_HAL_I2S_NORMAL,
                   .samples = AUDIO_HAL_16K_SAMPLES, .bits = AUDIO_HAL_BIT_LENGTH_16BITS },
  };
  uint32_t r = ESP_OK;
  r |= es7210_adc_init(&Wire, &cfg);
  r |= es7210_adc_config_i2s(cfg.codec_mode, &cfg.i2s_iface);
  r |= es7210_adc_set_gain((es7210_input_mics_t)(ES7210_INPUT_MIC1 | ES7210_INPUT_MIC2), (es7210_gain_value_t)MIC_GAIN);
  r |= es7210_adc_ctrl_state(cfg.codec_mode, AUDIO_HAL_CTRL_START);
  return r == ESP_OK;
}

void audioInit() {
  i2s.setPins(I2S_BCK_IO, I2S_WS_IO, I2S_DO_IO, I2S_DI_IO, I2S_MCK_IO);
  if (!i2s.begin(I2S_MODE_STD, 16000, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO, I2S_STD_SLOT_BOTH)) {
    Serial.println("I2S failed to start");
    return;
  }
  i2s.setTimeout(100);
  pinMode(PA_PIN, OUTPUT);
  digitalWrite(PA_PIN, LOW);           // the amplifier is only on while JazAI speaks
  bool a = codecInit();
  bool b = micInit();
  Serial.printf("speaker codec %s, microphone codec %s\n", a ? "ok" : "FAILED", b ? "ok" : "FAILED");
  audioOk = (a || b) && soundInit();
}

// ---- playback: mono 16-bit at any rate from the PC -> stereo 16 kHz
static double rsFrac = 0;
static int16_t rsPrev = 0;
static uint8_t oddByte = 0;
static bool haveOdd = false;
static int16_t outBuf[9500];

// Speech waits in a small buffer and a task of its own feeds the speaker from it, so drawing a picture never leaves a
// gap in the sound and the sound never stops the screen or the buttons.
#define SOUND_BYTES 24000                  // three quarters of a second
#define SOUND_PIECE 16400                  // the largest piece playChunk() can add (8192 bytes at 8 kHz)
static StreamBufferHandle_t soundBuf = nullptr;
static volatile bool soundCut = false;     // throw away what is waiting
static volatile float soundLevel = 0;      // how loud the piece now playing is

static void soundTask(void *) {
  static int16_t mono[160], both[320];     // 10 ms
  for (;;) {
    size_t n = xStreamBufferReceive(soundBuf, mono, sizeof(mono), pdMS_TO_TICKS(50)) / 2;
    if (soundCut) { if (xStreamBufferIsEmpty(soundBuf)) soundCut = false; continue; }
    if (!n) continue;
    float sum = 0;
    for (size_t i = 0; i < n; i++) { both[2 * i] = both[2 * i + 1] = mono[i]; sum += abs(mono[i]); }
    soundLevel = max((float)soundLevel, min(1.0f, sum / n / 5000.0f));
    if (i2s.write((uint8_t *)both, n * 4) != n * 4) delay(1);
  }
}

static bool soundInit() {
  static StaticStreamBuffer_t box;
  uint8_t *mem = (uint8_t *)ps_malloc(SOUND_BYTES + 1);
  if (!mem) mem = (uint8_t *)malloc(SOUND_BYTES + 1);
  if (!mem) return false;
  soundBuf = xStreamBufferCreateStatic(SOUND_BYTES + 1, 1, mem, &box);
  return soundBuf && xTaskCreatePinnedToCore(soundTask, "sound", 4096, nullptr, 5, nullptr, 1) == pdPASS;
}

static bool soundWaiting() { return soundBuf && !xStreamBufferIsEmpty(soundBuf); }
static bool soundRoom() { return !playing || !soundBuf || xStreamBufferSpacesAvailable(soundBuf) >= SOUND_PIECE; }
static void soundStop() { if (soundWaiting()) soundCut = true; }
static void soundAdd(const int16_t *mono, size_t samples) { if (soundBuf) xStreamBufferSend(soundBuf, mono, samples * 2, pdMS_TO_TICKS(200)); }

void resetPlayback() {
  rsFrac = 0; rsPrev = 0; haveOdd = false;
  soundStop();
  for (uint32_t t0 = millis(); soundCut && millis() - t0 < 200; ) delay(1);
}

void playChunk(const uint8_t *data, size_t len, int rate) {
  if (!audioOk || rate < 8000 || rate > 48000) return;
  static int16_t in[4400];
  size_t n = 0;
  size_t i = 0;
  if (haveOdd && len) { in[n++] = (int16_t)(oddByte | (data[0] << 8)); i = 1; haveOdd = false; }
  for (; i + 1 < len && n < 4096; i += 2) in[n++] = (int16_t)(data[i] | (data[i + 1] << 8));
  if (i < len) { oddByte = data[i]; haveOdd = true; }
  const double step = rate / 16000.0;
  size_t o = 0;
  for (size_t k = 0; k < n; k++) {
    int16_t cur = in[k];
    while (rsFrac < 1.0 && o < 9400) {
      int16_t s = (int16_t)(rsPrev + (cur - rsPrev) * rsFrac);
      outBuf[o++] = s;
      rsFrac += step;
    }
    rsFrac -= 1.0;
    rsPrev = cur;
  }
  soundAdd(outBuf, o);
}

void playSilence(int ms);

// Speaker amplifier: on just before the sound, off a moment after it.
void ampStart() {
  if (ampOn || !audioOk) return;
  digitalWrite(PA_PIN, HIGH);
  ampOn = true;
  playSilence(40);                                                 // time to switch on, so the first sound is not cut off
}

void ampTick(uint32_t now) {
  static uint32_t busyAt = 0;
  if (soundLevel > level) level = soundLevel;
  soundLevel = 0;
  if (playing || soundWaiting()) busyAt = now;
  else if (ampOn && now - busyAt > 300) { digitalWrite(PA_PIN, LOW); ampOn = false; }
}

void playSilence(int ms) {
  static const int16_t z[320] = {0};
  for (int t = 0; t < ms; t += 20) soundAdd(z, 320);
}

// ------------------------------------------------------------------ websocket (small client, no Origin header)
bool readExact(uint8_t *buf, size_t len, uint32_t timeoutMs) {
  uint32_t t0 = millis();
  size_t got = 0;
  while (got < len) {
    int a = net.available();
    if (a > 0) {
      int r = net.read(buf + got, min((size_t)a, len - got));
      if (r > 0) { got += r; t0 = millis(); }
    } else {
      if (!net.connected() || millis() - t0 > timeoutMs) return false;
      delay(1);
    }
  }
  return true;
}

// defined in netsetup.h
bool ensureTime();
void showError(const char *text);
void noteGood();
void openSettings();
void closeSettings();
extern bool settingsOpen;        // netsetup.h
extern int hostFails;            // devserial.h

// Connect to the PC at the address in network p and finish the WebSocket handshake.
bool wsConnectTo(const NetProfile &p) {
  plainNet.stop();
  tlsNet.stop();
  if (p.tls) {
    if (!ensureTime()) { showError("Clock not set"); return false; }     // the certificate check needs the date
    netp = &tlsNet;
    tlsNet.setCACert(TLS_ROOTS);
    tlsNet.setHandshakeTimeout(10);                                       // seconds; without these two a bad connection could hold the board for minutes
    if (!tlsNet.connect(p.host, p.port, 8000)) return false;
  } else {
    netp = &plainNet;
    if (!plainNet.connect(p.host, p.port, hostFails < 2 ? 4000 : 1500)) return false;      // nothing else runs while it waits: wait less when the PC seems to be off
    plainNet.setNoDelay(true);
  }
  uint8_t rnd[16], key[32];
  esp_fill_random(rnd, 16);
  size_t klen = 0;
  mbedtls_base64_encode(key, sizeof(key), &klen, rnd, 16);
  key[klen] = 0;
  if (p.tls && p.port == 443)
    net.printf("GET /ws HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n", p.host, key);
  else
    net.printf("GET /ws HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n", p.host, p.port, key);
  String head;
  uint32_t t0 = millis();
  while (millis() - t0 < 5000 && head.length() < 2048 && !head.endsWith("\r\n\r\n")) {
    if (net.available()) head += (char)net.read();
    else if (!net.connected()) break;
    else delay(1);
  }
  if (!head.startsWith("HTTP/1.1 101")) { net.stop(); return false; }
  return true;
}

void wsDrop();

// True when the connection takes more data now. When the PC has gone without a goodbye the send buffer stays full, and
// writing anyway would stop the whole board for ten seconds at a time.
static bool netCanSend(uint32_t waitMs) {
  int fd = netp == &tlsNet ? tlsNet.fd() : plainNet.fd();
  if (fd < 0) return false;
  fd_set set;
  FD_ZERO(&set);
  FD_SET(fd, &set);
  struct timeval tv = {(time_t)(waitMs / 1000), (suseconds_t)(waitMs % 1000 * 1000)};
  return select(fd + 1, nullptr, &set, nullptr, &tv) > 0;
}

bool wsSend(uint8_t opcode, const uint8_t *data, size_t len) {
  static uint8_t frame[2200];
  if (!net.connected() || len > 2000) return false;
  size_t n = 0;
  frame[n++] = 0x80 | opcode;
  if (len < 126) frame[n++] = 0x80 | len;
  else { frame[n++] = 0x80 | 126; frame[n++] = len >> 8; frame[n++] = len & 255; }
  uint8_t mask[4];
  esp_fill_random(mask, 4);
  memcpy(frame + n, mask, 4); n += 4;
  for (size_t i = 0; i < len; i++) frame[n + i] = data[i] ^ mask[i & 3];
  if (netCanSend(3000) && net.write(frame, n + len) == n + len) return true;
  wsDrop();                                                                // half a message cannot be taken back: start again
  return false;
}

void wsText(const char *s) { wsSend(1, (const uint8_t *)s, strlen(s)); }

void wsDrop() {
  net.stop();
  wsUp = false; paired = false; pairingShown = false; listening = false; playing = false;
  face = FACE_IDLE;
}

void sendHello() {
  char msg[160];
  if (token.length()) snprintf(msg, sizeof(msg), "{\"type\":\"hello\",\"device\":\"%s\",\"token\":\"%s\"}", DEVICE_NAME, token.c_str());
  else {
    snprintf(pairCode, sizeof(pairCode), "%06u", (unsigned)(esp_random() % 1000000));
    snprintf(msg, sizeof(msg), "{\"type\":\"hello\",\"device\":\"%s\",\"code\":\"%s\"}", DEVICE_NAME, pairCode);
  }
  wsText(msg);
}

void showError(const char *text) {
  asciiCopy(errorText, sizeof(errorText), text);
  errorUntil = millis() + 5000;
  devEv("error", errorText);
}

// The PC sends its time with "welcome" and with every "pong", so the clock needs no internet and follows daylight saving.
static void takeTime(JsonDocument &doc) {
  int64_t now = doc["now"] | (int64_t)0;
  int32_t offset = doc["utc_offset"] | (int32_t)0;
  if (now < 1700000000LL || now > 4102444800LL || offset < -50400 || offset > 50400) return;
  utcOffset = offset;
  clockSet = true;
  int64_t mine = (int64_t)time(nullptr);
  if (mine - now > 2 || now - mine > 2) { struct timeval tv = {(time_t)now, 0}; settimeofday(&tv, nullptr); }
}

void setLayout(int i) {
  if (i < 0 || i >= LAYOUT_COUNT || i == layoutNow) return;
  layoutNow = i;
  prefs.putInt("layout", i);
}

void setBrightnessPercent(int percent) {
  percent = constrain(percent, 10, 100);
  if (percent == brightPercent) return;
  brightPercent = percent;
  prefs.putInt("bright", percent);
  if (!screenOff) {
    brightNow = brightnessLevel(percent, dimmed);
    if (!panelWakingAt) panel->setBrightness(brightNow);
  }
}

void setSaver(int i) {
  if (i < 0 || i >= SAVER_COUNT || i == saverKind) return;
  saverKind = i;
  prefs.putInt("saver", i);
}

void setIdle(int i) {
  if (i < 0 || i >= IDLE_COUNT || i == idleKind) return;
  idleKind = i;
  prefs.putInt("idle", i);
}

// Nothing is going on, so the idle screen may come. Also when the PC is away or was never reached, or the battery would run down.
static bool mayRest(uint32_t now) {
  return mode == MODE_RUN && (paired || !pairingShown) && !settingsOpen && !listening && !playing && !soundWaiting() && face == FACE_IDLE
         && !active(reminderUntil, now) && !active(happyUntil, now);
}

// How long nothing has happened. `now` can be a moment older than lastActivity; that is 0, not a huge number.
static uint32_t quietFor(uint32_t now) { int32_t d = (int32_t)(now - lastActivity); return d > 0 ? (uint32_t)d : 0; }

void restNow() { lastActivity = millis() - plan.idleAfter - 1; }      // as if nothing had happened for a while

void onText(const uint8_t *payload, size_t len) {
  JsonDocument doc;
  if (deserializeJson(doc, (const char *)payload, len)) return;
  const char *type = doc["type"] | "";
  if (!strcmp(type, "pong")) { takeTime(doc); return; }   // the answer to our ping is not activity; waking on it kept the screen from ever dimming
  if (!dimmed || strcmp(type, "state") || strcmp(doc["value"] | "idle", "idle")) wakeScreen();      // "nothing going on" is no reason to light up
  if (!strcmp(type, "pairing")) {
    pairingShown = true;
    devEv("pair", pairCode);
  } else if (!strcmp(type, "welcome")) {
    paired = true; pairingShown = false; everPaired = true;
    takeTime(doc);
    noteGood();
    devEv("paired", nullptr);
    const char *t = doc["token"] | "";
    if (*t) { token = t; prefs.putString("token", token); }
    setStatus("Ready");
  } else if (!strcmp(type, "state")) {
    const char *v = doc["value"] | "idle";
    if (!strcmp(v, "listening")) face = FACE_LISTENING;
    else if (!strcmp(v, "thinking")) face = FACE_THINKING;
    else if (!strcmp(v, "speaking")) face = FACE_SPEAKING;
    else if (!listening) face = FACE_IDLE;
    if (face != FACE_IDLE) { reminderUntil = 0; happyUntil = 0; }   // you started talking: the bell or the smile is done
  } else if (!strcmp(type, "alert")) {
    asciiCopy(alertText, sizeof(alertText), doc["text"] | "");
    reminderAt = millis();
    reminderUntil = reminderAt + REMINDER_SHOW_MS;
  } else if (!strcmp(type, "ui")) {
    const char *action = doc["action"] | "";         // the PC only ever sends the fixed words "settings" or "close"
    if (!strcmp(action, "settings")) openSettings();
    else if (!strcmp(action, "close")) closeSettings();
  } else if (!strcmp(type, "happy")) {
    if (!listening && !playing) happyUntil = millis() + HAPPY_SHOW_MS;
  } else if (!strcmp(type, "transcript") || !strcmp(type, "reply")) {
    const char *text = doc["text"] | "";
    if (!strcmp(type, "transcript")) asciiCopy(caption, sizeof(caption), *text ? text : "(did not catch that)");
    else asciiCopy(caption, sizeof(caption), text);
    if (!strcmp(type, "transcript")) { asciiCopy(heardText, sizeof(heardText), *text ? text : "(did not catch that)"); replyText[0] = 0; }
    else asciiCopy(replyText, sizeof(replyText), text);
  } else if (!strcmp(type, "speak_start")) {
    resetPlayback();
    playing = true;
    ampStart();
  } else if (!strcmp(type, "speak_end")) {
    playing = false;
    if (audioOk) playSilence(100);
  } else if (!strcmp(type, "error")) {
    const char *m = doc["message"] | "Error";
    showError(m);
    if (!paired && strstr(m, "Not paired")) { token = ""; prefs.remove("token"); }
  }
}

static uint8_t rxBuf[9000];
static int speakRate = 24000;

// Reads what the PC sent, but never for long: while JazAI speaks there is always more to read, and the screen and the
// buttons must keep working. Speech is only fetched when there is room for it.
void wsPoll() {
  uint32_t began = millis();
  while (millis() - began < 60 && soundRoom() && net.connected() && net.available() > 0) {      // not "two bytes": a secure connection can hand out the first one alone and says nothing about the second
    uint8_t h[2];
    if (!readExact(h, 2, 1000)) { wsDrop(); return; }
    heardAt = millis();
    uint8_t op = h[0] & 0x0F;
    uint64_t len = h[1] & 0x7F;
    if (len == 126) { uint8_t e[2]; if (!readExact(e, 2, 1000)) { wsDrop(); return; } len = (e[0] << 8) | e[1]; }
    else if (len == 127) { uint8_t e[8]; if (!readExact(e, 8, 1000)) { wsDrop(); return; } len = 0; for (int i = 0; i < 8; i++) len = (len << 8) | e[i]; }
    if (len > 1000000) { wsDrop(); return; }
    if (len > sizeof(rxBuf)) {                     // a very long answer: its text does not fit, but the connection and the voice go on
      for (size_t left = len; left; ) { size_t n = min(left, sizeof(rxBuf)); if (!readExact(rxBuf, n, 3000)) { wsDrop(); return; } left -= n; }
      if (op == 1) caption[0] = replyText[0] = 0;
      continue;
    }
    if (len && !readExact(rxBuf, len, 3000)) { wsDrop(); return; }
    if (op == 1) {
      // speak_start carries the sample rate; read it before the audio arrives
      JsonDocument d;
      if (!deserializeJson(d, (const char *)rxBuf, len) && !strcmp(d["type"] | "", "speak_start")) speakRate = d["rate"] | 24000;
      onText(rxBuf, len);
    } else if (op == 2) {
      if (playing) playChunk(rxBuf, len, speakRate);
    } else if (op == 9) {
      wsSend(10, rxBuf, len);
    } else if (op == 8) {
      wsDrop(); return;
    }
  }
}

// ------------------------------------------------------------------ listening
void startListening() {
  if (!paired || !audioOk) return;
  wakeScreen();
  playing = false;
  soundStop();
  listening = true; speechSeen = false; quietSince = 0; listenStart = millis();
  face = FACE_LISTENING;
  wsText("{\"type\":\"listen_start\"}");
  static uint8_t junk[1280];
  i2s.readBytes((char *)junk, sizeof(junk));   // drop stale sound
}

void stopListening() {
  if (!listening) return;
  listening = false;
  face = FACE_THINKING;
  wsText("{\"type\":\"listen_end\"}");
}

void micTick() {
  static int16_t stereo[1280];   // 640 frames = 40 ms
  static int16_t mono[640];
  size_t got = i2s.readBytes((char *)stereo, sizeof(stereo));
  size_t frames = got / 4;
  if (!frames) return;
  double sum = 0;
  for (size_t i = 0; i < frames; i++) {
    int32_t l = stereo[2 * i], r = stereo[2 * i + 1];
    int32_t v = MIC_CHANNEL == 0 ? l : (MIC_CHANNEL == 1 ? r : (l + r) / 2);
    mono[i] = (int16_t)v;
    sum += (double)v * v;
  }
  float rms = sqrt(sum / frames);
  level = max(level, min(1.0f, rms / 4000.0f));
  wsSend(2, (const uint8_t *)mono, frames * 2);
  uint32_t now = millis();
  if (rms > VAD_START_RMS) { speechSeen = true; quietSince = 0; }
  else if (rms < VAD_END_RMS && !quietSince) quietSince = now;
  else if (rms >= VAD_END_RMS) quietSince = 0;
  static uint32_t lastLog = 0;
  if (now - lastLog > 1000) { lastLog = now; Serial.printf("mic rms %d speech=%d\n", (int)rms, speechSeen); }
  if (speechSeen && quietSince && now - quietSince > SILENCE_END_MS) stopListening();
  else if (!speechSeen && now - listenStart > NO_SPEECH_MS) stopListening();
  else if (now - listenStart > MAX_LISTEN_MS) stopListening();
}

// ------------------------------------------------------------------ networks, settings page, phone setup
#include "netsetup.h"
void saverTick(uint32_t now);
#include "devserial.h"

// ------------------------------------------------------------------ drawing
#define FACE_DY ((LCD_HEIGHT - 466) / 2)         // the round board's face, moved to the middle of a taller screen

// Seconds for the animations. They start again every 80 minutes, because small steps get lost in large numbers.
static float animTime(uint32_t now) { return (now % 4800000UL) / 1000.0f; }

// How far it is from waking (0) to being fully back on the home screen (1)
static float wakeUp(uint32_t now) {
  if (!wokeAt) return 1.0f;
  float u = (now - wokeAt) / 450.0f;
  if (u >= 4.0f) wokeAt = 0;
  return u >= 1.0f ? 1.0f : smooth01(u);
}

// The face for what JazAI is doing now, without any words.
static void liveFace(uint32_t now) {
  Look look = LOOK_IDLE;
  float drowsy = 0;
  if (active(happyUntil, now) && face == FACE_IDLE) look = LOOK_HAPPY;
  else if (face == FACE_LISTENING) look = LOOK_LISTENING;
  else if (face == FACE_THINKING) look = LOOK_THINKING;
  else if (face == FACE_SPEAKING || (face == FACE_IDLE && soundWaiting())) look = LOOK_SPEAKING;       // the last words are still to come
  else if (wokeAt && now - wokeAt < 800) look = LOOK_WAKE;
  else if (mayRest(now) && quietFor(now) > plan.idleAfter - DROWSY_MS) drowsy = clamp01((quietFor(now) - (plan.idleAfter - DROWSY_MS)) / (float)DROWSY_MS);
  showFaceNow(look, animTime(now), level, drowsy);
}

static void miniFace(int x, int y, float size) {
  uint32_t now = millis();
  FaceSpot s = {(float)x, (float)y, size};
  float back = wakeUp(now);
  if (back < 1) s = mixSpot(idleSpot, s, back);                    // flies back from where it slept
  pen.place(CX, FACE_CY, (int)s.x, (int)s.y, s.k, true);
  liveFace(now);
  pen.reset();
}

static void fillHome(HomeView &v, uint32_t now) {
  memset(&v, 0, sizeof(v));
  if (clockSet) {
    time_t t = time(nullptr) + utcOffset;
    struct tm tmv;
    gmtime_r(&t, &tmv);
    v.timeKnown = true;
    struct timeval tv;
    gettimeofday(&tv, nullptr);
    v.seconds = tmv.tm_sec + tv.tv_usec / 1000000.0f;
    v.hour = tmv.tm_hour; v.minute = tmv.tm_min; v.weekday = tmv.tm_wday; v.day = tmv.tm_mday; v.month = tmv.tm_mon + 1;
  }
  v.clock24 = clock24;
  v.battery = power.percent; v.charging = power.charging;
  static uint32_t wifiAt = 0; static int rssi = 0; static char ssid[33] = "";
  v.wifi = WiFi.status() == WL_CONNECTED;
  if (v.wifi && (!wifiAt || now - wifiAt > 3000)) { wifiAt = now; rssi = WiFi.RSSI(); strlcpy(ssid, WiFi.SSID().c_str(), sizeof(ssid)); }
  v.rssi = rssi;
  asciiCopy(v.ssid, sizeof(v.ssid), ssid);
  v.paired = paired;
  v.hasSlot = HAS_SD; v.cardIn = sdInfo.present; v.cardFreeMb = sdInfo.freeMb;
  v.heard = heardText; v.reply = replyText;
  v.note = ""; v.noteColor = C_DIM;
  if (active(errorUntil, now)) { v.note = errorText; v.noteColor = C_ERROR; }
  else if (face == FACE_LISTENING) { v.note = "Listening"; v.noteColor = C_LISTEN; }
  else if (face == FACE_THINKING) { v.note = "Thinking"; v.noteColor = C_THINK; }
  else if (face == FACE_SPEAKING) { v.note = "Speaking"; v.noteColor = C_SPEAK; }
  v.shift = (int)((now / 60000) % 5) * 2 - 4;
  v.dim = dimmed;
}

// Clock, Status and Words. Returns false when the big face should be drawn instead.
bool drawHome(uint32_t now) {
  if (layoutNow == LAYOUT_FACE || active(reminderUntil, now)) return false;
  HomeView v;
  fillHome(v, now);
  if (layoutNow == LAYOUT_CLOCK) layoutClock(v, miniFace);
  else if (layoutNow == LAYOUT_STATUS) layoutStatus(v, miniFace);
  else layoutWords(v, miniFace);
  dots(layoutNow, DOTS_Y);
  level *= 0.82f;
  return true;
}

void drawFace(uint32_t now) {
  if (active(reminderUntil, now)) {                                // the bell pops up
    float u = clamp01((now - reminderAt) / 260.0f), size = 0.82f + 0.18f * smooth01(u) + 0.04f * sinf(3.1416f * u);
    pen.place(CX, FACE_CY, CX, LCD_HEIGHT / 2, size, false);
    faceReminder(animTime(now), alertText);
    return;
  }
  if (wakeUp(now) < 1) { miniFace(CX, LCD_HEIGHT / 2, 1.0f); return; }
  liveFace(now);
  level *= 0.82f;
  if (active(happyUntil, now) && face == FACE_IDLE) { center("Glad to help", 372, 2, C_DIM); return; }

  // caption or status
  if (active(errorUntil, now)) center(errorText, 372, 2, C_ERROR);
  else if (!paired) center(status, 372, 2, C_DIM);
  else if (caption[0]) captionLines(caption, 360, 380, C_DIM);
}

void drawPairing() {
  center("Pair with JazAI", 90, 3, C_WHITE);
  char spaced[10];
  snprintf(spaced, sizeof(spaced), "%.3s %.3s", pairCode, pairCode + 3);
  center(spaced, 175, 7, C_THINK);
  center("In JazAI open", 275, 2, C_DIM);
  center("Settings > Companion", 300, 2, C_DIM);
  center("type this code, press Pair", 325, 2, C_DIM);
}

void drawPortal() {
  center("Set up JazAI Board", 90, 3, C_WHITE);
  center("1. Join this Wi-Fi:", 160, 2, C_DIM);
  center(apName, 185, 3, C_IDLE);
  center("password", 225, 2, C_DIM);
  center(apPass, 245, 3, C_IDLE);
  center("2. Open 192.168.4.1", 295, 2, C_DIM);
  center("in your browser", 320, 2, C_DIM);
  center("or plug in USB + DevTool", 352, 2, C_DIM);
}

void showFrame(uint32_t now);

void drawFrame() {
  static uint32_t last = 0;
  uint32_t now = millis();
  if (now - last < (dimmed && now - restedAt < 3000 ? 45u : plan.frameGap)) return;     // slow pictures need fewer frames, which saves power
  last = now;
  if (dimmed && !mayRest(now)) wakeScreen();                    // something happened: a reminder, an answer, a pairing code
  if (screenOff || !panelReady(now)) return;
  pen.reset();
  gfx->fillScreen(C_BLACK);
  if (settingsOpen && !active(reminderUntil, now)) { drawSettingsPage(); canvas->flush(); return; }
  if (dimmed) {
    HomeView v;
    fillHome(v, now);
    FaceSpot from = homeSpot(paired ? layoutNow : LAYOUT_FACE);
    idleSpot = drawIdleScreen(idleKind, v, animTime(now), (now - restedAt) / 1000.0f, from);
    showFrame(now);
    return;
  }
  if (mode == MODE_RUN && paired && !pairingShown && drawHome(now)) { drawGearIfAny(now); showFrame(now); return; }
  pen.place(0, 0, 0, FACE_DY, 1.0f, false);
  if (mode == MODE_PORTAL) drawPortal();
  else if (pairingShown) drawPairing();
  else if (!paired && everPaired) faceOffline(animTime(now), status);
  else if (!paired) {
    float t = now / 1000.0f;
    for (int i = 0; i < 3; i++) gfx->fillCircle(CX - 30 + i * 30, 215, 5 + (int)(4 * (1 + sinf(t * 4 - i))), C_IDLE);
    center("JazAI", 130, 4, C_WHITE);
    center(status, 270, 2, C_DIM);
    if (active(errorUntil, now)) center(errorText, 310, 2, C_ERROR);
  } else drawFace(now);
  pen.reset();
  drawGearIfAny(now);
  showFrame(now);
}

// Puts the finished picture on the glass, starts the idle screen and (on battery, later) switches the screen off.
static void screenDark() { brightNow = 0; screenOff = true; panelSleep(); }

void showFrame(uint32_t now) {
  canvas->flush();
  if (dimmed) {
    if (plan.darkAfter && quietFor(now) > plan.darkAfter && now - restedAt > 5000) { screenDark(); return; }
    int low = brightnessLevel(brightPercent, true);
    if (brightNow > low) { brightNow = now - restedAt > 2500 ? low : max(low, brightNow - 5); panel->setBrightness(brightNow); }      // fades down
    return;
  }
  if (!mayRest(now) || quietFor(now) <= plan.idleAfter) return;
  dimmed = true;
  restedAt = now;
  wokeAt = 0;
  if (idleKind == IDLE_OFF) screenDark();
}

// ------------------------------------------------------------------ setup portal
// The setup page (startPortal) is in netsetup.h; it handles up to four networks.

// ------------------------------------------------------------------ main
void netTick() {
  uint32_t now = millis();
  if (!linkUp()) { netLinkDown(now); return; }
  if (!wsUp) {
    setStatus("Looking for JazAI");
    if (now - lastTry < plan.retryGap && lastTry != 0) return;
    // Trying holds everything up for a moment, so not while the screen is still waking or somebody is using the board.
    if (panelWakingAt || !lastButton || gesture.down || (settingsOpen && (int32_t)(now - pageTouchedAt) < 4000)) return;
    lastTry = now;
    NetProfile target = nets[curNet];                 // a copy: an address found on the network is used but not saved over the setting
    if (!resolveTarget(target, now)) { setStatus("Looking for JazAI here"); return; }
    if (wsConnectTo(target)) { wsUp = true; paired = false; netFailSince = 0; hostFails = 0; heardAt = millis(); setStatus("Connected"); sendHello(); helloAt = now; lastPing = now; }
    else { hostFails++; showError("Cannot reach the PC"); noteReachFail(now); }
    return;
  }
  wsPoll();
  if (!net.connected() && wsUp) { wsDrop(); return; }
  if ((int32_t)(now - heardAt) > LINK_DEAD_MS) { wsDrop(); return; }     // the PC went to sleep or lost its network: nothing comes, not even an answer to our pings
  if (!paired && !pairingShown && now - helloAt > 12000) { wsDrop(); return; }
  // Not before the pairing: JazAI does not answer then, and hearing from us it would not send its own signs of life either.
  if (paired && now - lastPing > 15000) { lastPing = now; wsText("{\"type\":\"ping\"}"); }
}

void buttonTick() {
  bool b = digitalRead(BUTTON_PIN);
  uint32_t now = millis();
  static uint32_t pressedAt = 0;
  static bool holdDone = false;
  if (!b && pressedAt && !holdDone && !settingsOpen && mode == MODE_RUN && now - pressedAt > 1800) {
    holdDone = true;                       // hold BOOT for about two seconds: the settings page (works without touch)
    if (listening) { listening = false; face = FACE_IDLE; wsText("{\"type\":\"stop\"}"); }
    openSettings();
  }
  if (b) { holdDone = false; pressedAt = 0; }
  if (b != lastButton && now - lastButtonChange > 40) {
    lastButtonChange = now;
    lastButton = b;
    if (!b) {   // pressed
      pressedAt = now;
      if (mode == MODE_PORTAL) ESP.restart();   // leave the setup page
      wakeScreen();
      if (active(reminderUntil, now)) reminderUntil = 0;   // the first press only puts the bell away
      else if (mode == MODE_RUN && paired) {
        if (listening) stopListening(); else startListening();
      }
    }
  }
}

// The watch's PWR button: a short press shows the next home screen (holding it for six seconds switches the watch off).
void pwrButtonTick(uint32_t now) {
  if (PWR_BUTTON_PIN < 0) return;
  static uint32_t downAt = 0;
  bool down = digitalRead(PWR_BUTTON_PIN) == HIGH;
  if (down && !downAt) downAt = now ? now : 1;
  if (!down && downAt) {
    uint32_t held = now - downAt;
    downAt = 0;
    if (held < 40 || held > 1000 || mode != MODE_RUN) return;
    bool asleep = dimmed || screenOff;
    wakeScreen();
    if (settingsOpen) closeSettings();
    else if (!asleep && paired) setLayout(layoutStep(layoutNow, 1));
  }
}

// Finds the board, then makes the screen for it. Runs first: everything after it uses the pins chosen here.
struct ProbeWire {
  bool answers(uint8_t a) { Wire.beginTransmission(a); return Wire.endTransmission() == 0; }
  void reset(int pin) { pinMode(pin, OUTPUT); digitalWrite(pin, LOW); delay(30); digitalWrite(pin, HIGH); delay(150); pinMode(pin, INPUT); }
};

static void boardBegin() {
  Preferences hw;                        // its own space: resetting the settings does not forget the board
  hw.begin("jazaihw", false);
  int remembered = hw.getInt("board", 0), probed = 0;
  if (JAZAI_BOARD == 0) { ProbeWire probe; probed = probeBoard(probe); }
  int id = chooseBoard(JAZAI_BOARD, probed, remembered);
  if (probed && probed != remembered) hw.putInt("board", probed);
  hw.end();
  board = id == 206 ? &BOARD_206 : &BOARD_175;
  Serial.printf("board: %s (%s)\n", BOARD_NAME, JAZAI_BOARD ? "set when built" : probed ? "found" : remembered ? "remembered" : "assumed, no touch chip answered");
  CX = LCD_WIDTH / 2;
  idleSpot = {LCD_WIDTH / 2.0f, LCD_HEIGHT / 2.0f, 1.0f};
  bus = new Arduino_ESP32QSPI(LCD_CS, LCD_SCLK, LCD_SDIO0, LCD_SDIO1, LCD_SDIO2, LCD_SDIO3);
  panel = new Arduino_CO5300(bus, LCD_RESET, 0, LCD_WIDTH, LCD_HEIGHT, LCD_COL_OFFSET, 0, 0, 0);
  canvas = new Arduino_Canvas(LCD_WIDTH, LCD_HEIGHT, panel, 0, 0);
  pen.c = canvas;
}

void setup() {
#if ARDUINO_USB_CDC_ON_BOOT
  Serial.setTxTimeoutMs(5);              // a program that holds the port open but stops reading must not hold the board up
#endif
  Serial.begin(115200);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  Wire.begin(IIC_SDA, IIC_SCL);
  boardBegin();
  if (!canvas->begin()) for (;;) { Serial.println("display failed to start (no PSRAM? is this the right board?)"); delay(5000); }    // drawing without it, or starting the display a second time, would crash and restart for ever
  prefs.begin("jazai", false);
  brightPercent = constrain(prefs.getInt("bright", BRIGHTNESS_DEFAULT), 10, 100);
  saverKind = constrain(prefs.getInt("saver", SAVER_DEFAULT), 0, SAVER_COUNT - 1);
  brightNow = brightnessLevel(brightPercent, false);
  panel->setBrightness(brightNow);
  gfx->fillScreen(C_BLACK);
  center("JazAI", 200, 4, C_WHITE);
  canvas->flush();

  // BOOT held while the power comes on puts the chip in its flashing mode, before this program starts. So it is looked at
  // for a moment after the name appears.
  bool reset = false;
  for (uint32_t t0 = millis(); !reset && millis() - t0 < 1200; delay(20)) reset = (digitalRead(BUTTON_PIN) == LOW);
  if (reset) {
    center("Hold BOOT to reset...", 280, 2, C_DIM); canvas->flush();
    uint32_t t0 = millis();
    while (digitalRead(BUTTON_PIN) == LOW && millis() - t0 < 3000) delay(20);
    reset = (digitalRead(BUTTON_PIN) == LOW);
    if (reset) { prefs.clear(); brightPercent = BRIGHTNESS_DEFAULT; saverKind = SAVER_DEFAULT; }
  }
  token = prefs.getString("token", "");
  lastActivity = millis();
  layoutNow = constrain(prefs.getInt("layout", LAYOUT_DEFAULT), 0, LAYOUT_COUNT - 1);
  clock24 = prefs.getBool("clock24", false);
  idleKind = constrain(prefs.getInt("idle", IDLE_SCREEN_DEFAULT), 0, IDLE_COUNT - 1);
  if (PWR_BUTTON_PIN >= 0) pinMode(PWR_BUTTON_PIN, INPUT);
  touchInit();
  powerTick(millis());
  sdMount();
  bool haveNets = loadNets();
  { char b[48]; snprintf(b, sizeof(b), "%s; last reset: %s", haveNets ? "networks saved" : "no network saved", devResetName((int)esp_reset_reason())); devEv("boot", b); }
  if (!haveNets) { startPortal(); return; }
  audioInit();
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  setStatus("Joining Wi-Fi");
}

// Works out what may be saved right now and does it. Cheap: it only acts when something changes.
void saverTick(uint32_t now) {
  saving = savingNow(saverKind, power);
  bool busy = listening || playing || soundWaiting() || face != FACE_IDLE || settingsOpen || gesture.down || pairingShown || active(reminderUntil, now) || active(happyUntil, now);
  Doing doing = busy ? DOING_WORK : screenOff ? DOING_DARK : dimmed ? DOING_IDLE_SCREEN : DOING_NOTHING;
  plan = planFor(saving, onBattery(power), doing, idleKind == IDLE_CLOCK);
  static int mhz = 0;
  if (plan.cpuMhz != mhz) { mhz = plan.cpuMhz; setCpuFrequencyMhz(mhz); }
  bool nap = plan.radioNaps && nets[curNet].kind != NET_BOARD;     // the board's own Wi-Fi must stay awake
  if (nap != radioNapping) { radioNapping = nap; WiFi.setSleep(nap); }
  ampTick(now);
}

// A time that has passed is forgotten. Kept, it would look like the future again 25 days later.
static void expire(uint32_t &until, uint32_t now) { if (until && !active(until, now)) until = 0; }

void loop() {
  buttonTick();
  expire(errorUntil, millis()); expire(reminderUntil, millis()); expire(happyUntil, millis());
  powerTick(millis());
  pwrButtonTick(millis());
  devSerialTick(millis());         // USB commands from the DevTool (also while the setup page is showing)
  if (mode == MODE_PORTAL) { web.handleClient(); portalTick(millis()); ampTick(millis()); drawFrame(); delay(2); return; }
  settingsTick(millis());
  saverTick(millis());
  netTick();
  if (listening && wsUp) micTick();
  drawFrame();
  if (plan.nap) delay(plan.nap);
}
