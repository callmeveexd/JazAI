// JazAI companion firmware for the Waveshare ESP32-S3-Touch-AMOLED-1.75C.
// The PC does the listening, thinking and speaking; this board is the face, microphone and speaker.
// Protocol: docs/companion.md in the JazAI repository.
//
// Setup is on the board: on first start it opens its own Wi-Fi "JazAI-Setup-xxxx" and a page at
// 192.168.4.1 where you enter your Wi-Fi and your PC's address. Hold BOOT while powering on to reset.
// Press BOOT to start talking, press it again to stop (it also stops by itself when you go quiet).

#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WebServer.h>
#include <Preferences.h>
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

// ------------------------------------------------------------------ display
Arduino_DataBus *bus = new Arduino_ESP32QSPI(LCD_CS, LCD_SCLK, LCD_SDIO0, LCD_SDIO1, LCD_SDIO2, LCD_SDIO3);
Arduino_CO5300 *panel = new Arduino_CO5300(bus, LCD_RESET, 0, LCD_WIDTH, LCD_HEIGHT, 6, 0, 0, 0);
Arduino_Canvas *gfx = new Arduino_Canvas(LCD_WIDTH, LCD_HEIGHT, panel, 0, 0);

const int CX = LCD_WIDTH / 2;
#define C_BLACK RGB565(0, 0, 0)
#define C_WHITE RGB565(235, 240, 245)
#define C_DIM   RGB565(110, 120, 130)
#define C_IDLE  RGB565(70, 190, 200)
#define C_LISTEN RGB565(90, 220, 120)
#define C_THINK RGB565(255, 190, 60)
#define C_SPEAK RGB565(230, 110, 200)
#define C_ERROR RGB565(255, 90, 90)

// ------------------------------------------------------------------ state
enum Mode { MODE_PORTAL, MODE_RUN };
enum Face { FACE_IDLE, FACE_LISTENING, FACE_THINKING, FACE_SPEAKING };

Mode mode = MODE_RUN;
Face face = FACE_IDLE;
Preferences prefs;
String wifiSsid, wifiPass, pcHost, token;

WiFiClient net;
bool wsUp = false;        // websocket handshake finished
bool paired = false;      // server said welcome
bool pairingShown = false;
char pairCode[8] = "";
char status[48] = "Starting";
char caption[80] = "";
char errorText[64] = "";
uint32_t errorUntil = 0;
uint32_t lastTry = 0, lastPing = 0, helloAt = 0, lastActivity = 0;
bool dimmed = false;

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

static void wakeScreen() {
  lastActivity = millis();
  if (dimmed) { panel->setBrightness(BRIGHTNESS_ACTIVE); dimmed = false; }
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
  const es8311_clock_config_t clk = { false, false, true, 16000 * 256, 16000 };
  if (es8311_init(h, &clk, ES8311_RESOLUTION_16, ES8311_RESOLUTION_16) != ESP_OK) return false;
  if (es8311_sample_frequency_config(h, clk.mclk_frequency, clk.sample_frequency) != ESP_OK) return false;
  es8311_microphone_config(h, false);
  es8311_voice_volume_set(h, SPEAKER_VOLUME, NULL);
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
  digitalWrite(PA_PIN, HIGH);
  bool a = codecInit();
  bool b = micInit();
  Serial.printf("speaker codec %s, microphone codec %s\n", a ? "ok" : "FAILED", b ? "ok" : "FAILED");
  audioOk = a || b;
}

// ---- playback: mono 16-bit at any rate from the PC -> stereo 16 kHz
static double rsFrac = 0;
static int16_t rsPrev = 0;
static uint8_t oddByte = 0;
static bool haveOdd = false;
static int16_t outBuf[2 * 9500];

void resetPlayback() { rsFrac = 0; rsPrev = 0; haveOdd = false; }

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
  float sum = 0;
  for (size_t k = 0; k < n; k++) {
    int16_t cur = in[k];
    while (rsFrac < 1.0 && o < 9400) {
      int16_t s = (int16_t)(rsPrev + (cur - rsPrev) * rsFrac);
      outBuf[2 * o] = s; outBuf[2 * o + 1] = s;
      sum += abs(s);
      o++;
      rsFrac += step;
    }
    rsFrac -= 1.0;
    rsPrev = cur;
  }
  if (o) {
    level = max(level, min(1.0f, (sum / o) / 5000.0f));
    i2s.write((uint8_t *)outBuf, o * 4);
  }
}

void playSilence(int ms) {
  static int16_t z[640];
  memset(z, 0, sizeof(z));
  for (int t = 0; t < ms; t += 20) i2s.write((uint8_t *)z, sizeof(z));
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

bool wsConnect() {
  if (!net.connect(pcHost.c_str(), SERVER_PORT, 4000)) return false;
  net.setNoDelay(true);
  uint8_t rnd[16], key[32];
  esp_fill_random(rnd, 16);
  size_t klen = 0;
  mbedtls_base64_encode(key, sizeof(key), &klen, rnd, 16);
  key[klen] = 0;
  net.printf("GET /ws HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
             "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n", pcHost.c_str(), SERVER_PORT, key);
  String head;
  uint32_t t0 = millis();
  while (millis() - t0 < 5000 && !head.endsWith("\r\n\r\n")) {
    if (net.available()) head += (char)net.read();
    else if (!net.connected()) break;
    else delay(1);
  }
  if (!head.startsWith("HTTP/1.1 101")) { net.stop(); return false; }
  return true;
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
  return net.write(frame, n + len) == n + len;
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
}

void onText(const uint8_t *payload, size_t len) {
  JsonDocument doc;
  if (deserializeJson(doc, (const char *)payload, len)) return;
  const char *type = doc["type"] | "";
  wakeScreen();
  if (!strcmp(type, "pairing")) {
    pairingShown = true;
  } else if (!strcmp(type, "welcome")) {
    paired = true; pairingShown = false;
    const char *t = doc["token"] | "";
    if (*t) { token = t; prefs.putString("token", token); }
    setStatus("Ready");
  } else if (!strcmp(type, "state")) {
    const char *v = doc["value"] | "idle";
    if (!strcmp(v, "listening")) face = FACE_LISTENING;
    else if (!strcmp(v, "thinking")) face = FACE_THINKING;
    else if (!strcmp(v, "speaking")) face = FACE_SPEAKING;
    else if (!listening) face = FACE_IDLE;
  } else if (!strcmp(type, "transcript") || !strcmp(type, "reply")) {
    const char *text = doc["text"] | "";
    if (!strcmp(type, "transcript")) asciiCopy(caption, sizeof(caption), *text ? text : "(did not catch that)");
    else asciiCopy(caption, sizeof(caption), text);
  } else if (!strcmp(type, "speak_start")) {
    resetPlayback();
    playing = true;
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

void wsPoll() {
  while (net.connected() && net.available() >= 2) {
    uint8_t h[2];
    if (!readExact(h, 2, 1000)) { wsDrop(); return; }
    uint8_t op = h[0] & 0x0F;
    uint64_t len = h[1] & 0x7F;
    if (len == 126) { uint8_t e[2]; if (!readExact(e, 2, 1000)) { wsDrop(); return; } len = (e[0] << 8) | e[1]; }
    else if (len == 127) { uint8_t e[8]; if (!readExact(e, 8, 1000)) { wsDrop(); return; } len = ((uint64_t)e[4] << 24) | (e[5] << 16) | (e[6] << 8) | e[7]; }
    if (len > sizeof(rxBuf)) { wsDrop(); return; }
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

// ------------------------------------------------------------------ drawing
static void center(const char *s, int y, int size, uint16_t color) {
  int16_t x1, y1; uint16_t w, h;
  gfx->setTextSize(size);
  gfx->getTextBounds(s, 0, 0, &x1, &y1, &w, &h);
  gfx->setCursor(CX - (int)w / 2, y);
  gfx->setTextColor(color);
  gfx->print(s);
}

static void smile(int cx, int cy, int halfWidth, int depth, int thick, uint16_t color) {
  for (int x = -halfWidth; x <= halfWidth; x++) {
    float u = (float)x / halfWidth;
    int y = cy + (int)(depth * (1.0f - u * u));   // ends high, middle low
    gfx->fillCircle(cx + x, y, thick, color);
  }
}

static void ring(uint16_t color, float extra) {
  int r = 214 + (int)(extra * 10);
  for (int k = 0; k < 4; k++) gfx->drawCircle(CX, CX, r - k, color);
}

void drawFace(uint32_t now) {
  float t = now / 1000.0f;
  uint16_t accent = face == FACE_LISTENING ? C_LISTEN : face == FACE_THINKING ? C_THINK : face == FACE_SPEAKING ? C_SPEAK : C_IDLE;
  ring(accent, face == FACE_IDLE ? 0 : level);

  // eyes
  int eyeW = 58, eyeH = 70, eyeY = 185, dx = 82, shiftX = 0, shiftY = 0;
  if (face == FACE_LISTENING) eyeH = 90;
  if (face == FACE_THINKING) { eyeH = 60; shiftX = (int)(18 * sinf(t * 1.6f)); shiftY = -16; }
  float cyc = fmodf(t, 4.3f);
  if (cyc > 4.1f) eyeH = max(6, (int)(eyeH * fabsf(cyc - 4.2f) / 0.1f));   // blink
  int bob = (int)(3 * sinf(t * 1.2f));
  for (int side = -1; side <= 1; side += 2) {
    int ex = CX + side * dx + shiftX - eyeW / 2;
    int ey = eyeY + shiftY + bob - eyeH / 2;
    gfx->fillRoundRect(ex, ey, eyeW, eyeH, min(eyeW, eyeH) / 2, C_WHITE);
  }

  // mouth
  if (face == FACE_SPEAKING) {
    int mh = 8 + (int)(level * 46);
    gfx->fillEllipse(CX, 310, 42, mh, accent);
  } else if (face == FACE_LISTENING) {
    gfx->fillEllipse(CX, 308, 22 + (int)(level * 14), 10 + (int)(level * 16), accent);
  } else if (face == FACE_THINKING) {
    for (int i = 0; i < 3; i++) {
      float a = t * 3.0f - i * 0.7f;
      int r = 6 + (int)(4 * (1 + sinf(a)));
      gfx->fillCircle(CX - 40 + i * 40, 312, r, accent);
    }
  } else {
    smile(CX, 296, 60, 22, 4, accent);
  }
  level *= 0.82f;

  // caption or status
  if (errorUntil > now) {
    center(errorText, 372, 2, C_ERROR);
  } else if (!paired) {
    center(status, 372, 2, C_DIM);
  } else if (caption[0]) {
    char a[26], b[26];
    size_t n = strlen(caption);
    size_t cut = n <= 24 ? n : 24;
    if (n > 24) { while (cut > 12 && caption[cut] != ' ') cut--; }
    strlcpy(a, caption, min(cut + 1, sizeof(a)));
    const char *rest = caption + cut;
    while (*rest == ' ') rest++;
    strlcpy(b, rest, 25);
    if (strlen(rest) > 24) { b[21] = '.'; b[22] = '.'; b[23] = '.'; b[24] = 0; }
    center(a, 360, 2, C_DIM);
    if (b[0]) center(b, 380, 2, C_DIM);
  }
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
}

void drawFrame() {
  static uint32_t last = 0;
  uint32_t now = millis();
  if (now - last < 45) return;
  last = now;
  gfx->fillScreen(C_BLACK);
  if (mode == MODE_PORTAL) drawPortal();
  else if (pairingShown) drawPairing();
  else if (!paired) {
    float t = now / 1000.0f;
    for (int i = 0; i < 3; i++) gfx->fillCircle(CX - 30 + i * 30, 215, 5 + (int)(4 * (1 + sinf(t * 4 - i))), C_IDLE);
    center("JazAI", 130, 4, C_WHITE);
    center(status, 270, 2, C_DIM);
    if (errorUntil > now) center(errorText, 310, 2, C_ERROR);
  } else drawFace(now);
  gfx->flush();
  if (!dimmed && mode == MODE_RUN && paired && !listening && !playing && face == FACE_IDLE && now - lastActivity > IDLE_DIM_MS) {
    panel->setBrightness(BRIGHTNESS_DIM);
    dimmed = true;
  }
}

// ------------------------------------------------------------------ setup portal
const char PAGE[] PROGMEM =
  "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
  "<body style='font-family:sans-serif;max-width:26em;margin:2em auto;padding:0 1em'>"
  "<h2>JazAI Board setup</h2><form method=post action=/save>"
  "<p>Wi-Fi name<br><input name=ssid style='width:100%' required>"
  "<p>Wi-Fi password<br><input name=pass type=password style='width:100%'>"
  "<p>PC address (the computer running JazAI, for example 192.168.1.20)<br><input name=host style='width:100%' required>"
  "<p><button>Save and restart</button></form>"
  "<p style='color:#666'>On the PC: press Win+R, type cmd, then run ipconfig and read the IPv4 address. "
  "In JazAI, Settings &gt; Companion, tick both boxes.</p>";

void startPortal() {
  mode = MODE_PORTAL;
  uint8_t mac[6];
  WiFi.macAddress(mac);
  snprintf(apName, sizeof(apName), "JazAI-Setup-%02X%02X", mac[4], mac[5]);
  snprintf(apPass, sizeof(apPass), "%08u", (unsigned)(esp_random() % 100000000));
  WiFi.mode(WIFI_AP);
  WiFi.softAP(apName, apPass);
  web.on("/", HTTP_GET, []() { web.send_P(200, "text/html", PAGE); });
  web.on("/save", HTTP_POST, []() {
    String s = web.arg("ssid"), p = web.arg("pass"), h = web.arg("host");
    h.trim();
    if (!s.length() || !h.length()) { web.send(400, "text/plain", "Wi-Fi name and PC address are required."); return; }
    prefs.putString("ssid", s); prefs.putString("pass", p); prefs.putString("host", h);
    prefs.remove("token");
    web.send(200, "text/html", "<body style='font-family:sans-serif'><h3>Saved.</h3><p>The board is restarting. You can close this page.");
    delay(800);
    ESP.restart();
  });
  web.begin();
}

// ------------------------------------------------------------------ main
void netTick() {
  uint32_t now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    if (wsUp) wsDrop();
    setStatus("Joining Wi-Fi");
    if (now - lastTry > 15000 || lastTry == 0) { lastTry = now; WiFi.disconnect(); WiFi.begin(wifiSsid.c_str(), wifiPass.c_str()); }
    return;
  }
  if (!wsUp) {
    setStatus("Looking for JazAI");
    if (now - lastTry < 3000 && lastTry != 0) return;
    lastTry = now;
    if (wsConnect()) { wsUp = true; paired = false; sendHello(); helloAt = now; lastPing = now; setStatus("Connected"); }
    else showError("Cannot reach the PC");
    return;
  }
  wsPoll();
  if (!net.connected() && wsUp) { wsDrop(); return; }
  if (!paired && !pairingShown && now - helloAt > 12000) { wsDrop(); return; }
  if (now - lastPing > 15000) { lastPing = now; wsText("{\"type\":\"ping\"}"); }
}

void buttonTick() {
  bool b = digitalRead(BUTTON_PIN);
  uint32_t now = millis();
  if (b != lastButton && now - lastButtonChange > 40) {
    lastButtonChange = now;
    lastButton = b;
    if (!b) {   // pressed
      wakeScreen();
      if (mode == MODE_RUN && paired) {
        if (listening) stopListening(); else startListening();
      }
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  Wire.begin(IIC_SDA, IIC_SCL);
  if (!gfx->begin()) Serial.println("display failed to start");
  panel->setBrightness(BRIGHTNESS_ACTIVE);
  gfx->fillScreen(C_BLACK);
  center("JazAI", 200, 4, C_WHITE);
  gfx->flush();

  prefs.begin("jazai", false);
  bool reset = (digitalRead(BUTTON_PIN) == LOW);
  if (reset) {
    center("Hold BOOT to reset...", 280, 2, C_DIM); gfx->flush();
    uint32_t t0 = millis();
    while (digitalRead(BUTTON_PIN) == LOW && millis() - t0 < 3000) delay(20);
    reset = (digitalRead(BUTTON_PIN) == LOW);
    if (reset) { prefs.clear(); }
  }
  wifiSsid = prefs.getString("ssid", ""); wifiPass = prefs.getString("pass", "");
  pcHost = prefs.getString("host", ""); token = prefs.getString("token", "");
  lastActivity = millis();
  if (!wifiSsid.length() || !pcHost.length()) { startPortal(); return; }
  audioInit();
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  setStatus("Joining Wi-Fi");
}

void loop() {
  buttonTick();
  if (mode == MODE_PORTAL) { web.handleClient(); drawFrame(); delay(2); return; }
  netTick();
  if (listening && wsUp) micTick();
  drawFrame();
}
