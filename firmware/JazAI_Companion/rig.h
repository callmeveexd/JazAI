#pragma once
// The moving face. Every expression is only a list of numbers (a Pose): how open the eyes are, where they look, how the
// mouth bends. The face on the screen follows the wanted numbers on springs, so one expression flows into the next
// instead of jumping, with a little bounce. Blinks, the voice and hops are added on top so that they stay quick.
//
// Include after faces.h (it uses its colours, ring(), wave(), sparkle() and the pen).

enum Look { LOOK_IDLE = 0, LOOK_LISTENING, LOOK_THINKING, LOOK_SPEAKING, LOOK_SLEEPY, LOOK_HAPPY, LOOK_WAKE, LOOK_COUNT };

struct Pose {
  float eyeW, eyeH, eyeCurve, eyeLine, eyeY;       // half width, half height, bend (+ hangs down, - arches up), line thickness
  float lookX, lookY, tilt, wink;                  // where the eyes look, one eye larger than the other, right eye closed
  float mouthW, mouthH, mouthCurve, mouthLine, mouthX, mouthY;
  float headX, headY;
  float hear, talk, think, sleep, joy;             // 0..1, how much of each extra is showing
  float r, g, b;                                   // colour of the ring and the mouth
};
static const int POSE_N = sizeof(Pose) / sizeof(float);

struct Rig {
  Pose now, speed;
  float at = -1;                                   // the time of the last step
};
static Rig rig;

static inline float mix(float a, float b, float k) { return a + (b - a) * k; }
static inline float clamp01(float v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
static inline float smooth01(float v) { v = clamp01(v); return v * v * (3 - 2 * v); }

// The same number every time for the same n, but without a visible pattern.
static inline uint32_t scatter(uint32_t n) { n = (n ^ 61u) ^ (n >> 16); n *= 9u; n ^= n >> 4; n *= 0x27d4eb2du; return n ^ (n >> 15); }

static inline void poseColor(Pose &p, uint16_t c) { p.r = (c >> 11) & 31; p.g = (c >> 5) & 63; p.b = c & 31; }
static inline uint16_t rgbOf(const Pose &p) {
  int r = (int)(p.r + 0.5f), g = (int)(p.g + 0.5f), b = (int)(p.b + 0.5f);
  r = r < 0 ? 0 : r > 31 ? 31 : r; g = g < 0 ? 0 : g > 63 ? 63 : g; b = b < 0 ? 0 : b > 31 ? 31 : b;
  return (uint16_t)((r << 11) | (g << 5) | b);
}

// Blinks come every few seconds at uneven moments, sometimes twice in a row. 1 = open.
static inline float blinkNow(float t) {
  uint32_t n = (uint32_t)(t / 3.1f), h = scatter(n + 7);
  float u = t - n * 3.1f - 0.3f - (h % 1000) * 0.0016f;
  if ((h & 0x3000) == 0 && u > 0.27f) u -= 0.27f;                  // one in four is a double blink
  if (u < 0 || u > 0.2f) return 1.0f;
  return 0.06f + 0.94f * fabsf(u - 0.1f) / 0.1f;
}

// ------------------------------------------------------------------ the expressions
static inline Pose poseBase(uint16_t color) {
  Pose p;
  memset(&p, 0, sizeof(p));
  p.eyeW = 29; p.eyeH = 35; p.eyeY = 185;
  p.mouthW = 60; p.mouthCurve = 22; p.mouthLine = 4; p.mouthY = 296;
  poseColor(p, color);
  return p;
}

// Waiting: every five seconds it does something small, never the same thing twice in a row.
static inline int idleAct(float t) {
  uint32_t n = (uint32_t)(t / 5.0f);
  float u = t - n * 5.0f;
  if (u < 0.8f || u > 3.3f) return -1;
  return (int)((n * 3u + scatter(n / 8u)) % 8u);
}

static inline Pose poseIdle(float t) {
  Pose p = poseBase(C_IDLE);
  float u = fmodf(t, 5.0f) - 0.8f;                                 // seconds into the act
  switch (idleAct(t)) {
    case 0: p.lookX = -24; p.tilt = -0.08f; break;                 // looks left
    case 1: p.lookX = 24; p.tilt = 0.08f; break;                   // looks right
    case 2: p.lookX = 20 * sinf(u * 2.5f); p.lookY = -16 * fabsf(cosf(u * 1.25f)); break;            // looks around
    case 3: p.mouthW = 70; p.mouthCurve = 36; p.eyeH = 30; p.joy = 0.35f; break;                     // a broad smile
    case 4: p.tilt = 0.26f; p.lookX = 12; p.lookY = -6; p.mouthW = 34; p.mouthCurve = 8; p.mouthX = 10; break;   // curious
    case 5: p.mouthW = 14; p.mouthH = 9; p.mouthCurve = 0; p.lookY = -12; p.lookX = -14; p.headX = 5 * sinf(u * 5); break;   // whistles
    case 6: p.wink = (u > 0.4f && u < 1.2f) ? 1.0f : 0.0f; p.mouthX = 10; p.mouthW = 50; p.mouthCurve = 28; break;            // winks
    case 7: p.headX = 9 * sinf(u * 5.2f); p.mouthCurve = 28; break;                                   // sways
    default: break;
  }
  return p;
}

// The last seconds before the idle screen (d runs from 0 to 1): heavy eyes, one yawn, heavier eyes.
static inline void makeDrowsy(Pose &p, float d) {
  p.lookX = p.lookY = p.tilt = p.wink = p.headX = p.joy = 0;
  p.mouthX = 0;
  p.eyeY = 192; p.headY = 6 * d;
  p.mouthW = 40; p.mouthCurve = 8;
  p.eyeH = d < 0.35f ? 20 : 12;
  if (d > 0.35f && d < 0.72f) {
    p.eyeH = 0; p.eyeLine = 4; p.eyeCurve = -8;                    // squeezed shut while it yawns
    p.mouthW = 27; p.mouthH = 36; p.mouthCurve = 0; p.mouthY = 304; p.headY = -6;
  }
}

static inline Pose poseFor(Look look, float t, float drowsy) {
  Pose p;
  switch (look) {
    case LOOK_LISTENING:
      p = poseBase(C_LISTEN);
      p.eyeW = 31; p.eyeH = 44; p.lookY = -3;
      p.tilt = 0.10f * sinf(t * 1.3f); p.headX = 4 * sinf(t * 1.3f);   // leans its head from side to side
      p.mouthW = 21; p.mouthH = 6; p.mouthCurve = 3; p.mouthLine = 3; p.mouthY = 306;
      p.hear = 1;
      return p;
    case LOOK_THINKING: {
      p = poseBase(C_THINK);
      float side = fmodf(t, 4.8f) < 2.4f ? 1.0f : -1.0f;           // looks up to one side, then to the other
      p.eyeH = 29; p.eyeY = 172; p.lookX = 20 * side; p.lookY = -9; p.tilt = 0.14f * side;
      p.mouthW = 0; p.mouthCurve = 0; p.mouthLine = 0; p.mouthY = 310;
      p.think = 1;
      return p;
    }
    case LOOK_SPEAKING:
      p = poseBase(C_SPEAK);
      p.lookX = 7 * sinf(t * 0.9f); p.headX = 3 * sinf(t * 2.1f);
      p.mouthW = 44; p.mouthH = 1; p.mouthCurve = 12; p.mouthLine = 4; p.mouthY = 300;
      p.talk = 1;
      return p;
    case LOOK_SLEEPY: {
      p = poseBase(C_DIM);
      float br = sinf(t * 1.3f);                                   // slow breathing
      p.eyeW = 30; p.eyeH = 0; p.eyeLine = 4; p.eyeCurve = 14 + 2 * br; p.eyeY = 190;
      p.mouthW = 13 + 2 * br; p.mouthH = 6 + 4 * br; p.mouthCurve = 0; p.mouthLine = 0; p.mouthY = 304;
      p.headY = 5 * br;
      p.sleep = 1;
      return p;
    }
    case LOOK_HAPPY:
      p = poseBase(C_LISTEN);
      p.eyeW = 31; p.eyeH = 0; p.eyeLine = 5; p.eyeCurve = -21; p.eyeY = 205;
      p.mouthW = 74; p.mouthCurve = 44; p.mouthLine = 5; p.mouthY = 282;
      p.joy = 1;
      return p;
    case LOOK_WAKE:                                                // just woken: wide eyes, a small gasp
      p = poseBase(C_IDLE);
      p.eyeW = 33; p.eyeH = 46; p.eyeY = 180; p.headY = -8;
      p.mouthW = 15; p.mouthH = 12; p.mouthCurve = 0; p.mouthLine = 0; p.mouthY = 304;
      return p;
    default:
      p = poseIdle(t);
      if (drowsy > 0) makeDrowsy(p, drowsy);
      return p;
  }
}

// Moves the face on the screen towards the wanted pose. A jump of the clock or a long pause simply puts it there.
static inline void rigStep(const Pose &want, float t) {
  float dt = t - rig.at;
  bool first = rig.at < 0 || dt > 2.0f;
  rig.at = t;
  if (first) { rig.now = want; memset(&rig.speed, 0, sizeof(rig.speed)); return; }
  if (dt < 0) dt = 0.045f;                                         // the clock of the animation started again
  if (dt > 0.25f) dt = 0.25f;
  int steps = (int)(dt / 0.012f) + 1;
  float h = dt / steps;
  const float w = 15.0f, damp = 0.72f;                             // how quick, and how much it bounces
  float *x = &rig.now.eyeW, *v = &rig.speed.eyeW;
  const float *goal = &want.eyeW;
  for (int s = 0; s < steps; s++) for (int i = 0; i < POSE_N; i++) {
    v[i] += (w * w * (goal[i] - x[i]) - 2 * damp * w * v[i]) * h;
    x[i] += v[i] * h;
  }
}

// ------------------------------------------------------------------ drawing
// One shape for every eye and mouth: a bent line of some thickness that can open into an oval.
static void lens(float cx, float cy, float hw, float open, float bend, float line, uint16_t color) {
  if (open < 0) open = 0;
  line = max(0.0f, line) * (1 - 0.95f * clamp01(open / 14));       // the more it opens, the less there is of the line
  if (hw < 1.5f || open + line < 0.8f) return;
  int step = gfx->k < 0.6f ? 2 : 1, n = (int)(hw + 0.5f);
  float r = open < hw ? open : hw, straight = open - r;
  for (int x = -n; x <= n; x += step) {
    float u = x / (n + 0.5f), q = 1 - u * u, slope = 2 * bend * u / hw;
    float half = straight + r * sqrtf(q) + line * sqrtf(1 + slope * slope), y = cy + bend * q;
    gfx->fillRect((int)floorf(cx + x + 0.5f), (int)floorf(y - half + 0.5f), step, max(1, (int)(2 * half + 0.5f)), color);
  }
  if (line >= 1.5f && straight < line) for (int side = -1; side <= 1; side += 2)      // round ends
    gfx->fillCircle((int)(cx + side * n), (int)floorf(cy + 0.5f), (int)(line + 0.5f), color);
}

// A point on the edge of the glass, `in` pixels inside it. u runs clockwise from the top, 0 to 1. Works for both glasses.
static void rimPoint(float u, float in, float &x, float &y) {
  float w = LCD_WIDTH - 2 * in, h = LCD_HEIGHT - 2 * in, r = (SCREEN_ROUND ? LCD_WIDTH / 2.0f : 88.0f) - in;
  if (r > w / 2) r = w / 2;
  float a = w - 2 * r, b = h - 2 * r, c = 1.5707963f * r;          // straight across, straight down, one corner
  float s = (u - floorf(u)) * (2 * a + 2 * b + 4 * c);
  float mx = LCD_WIDTH / 2.0f, my = LCD_HEIGHT / 2.0f, ang;
  if (s < a / 2) { x = mx + s; y = my - h / 2; return; }
  s -= a / 2;
  if (s < c) { ang = s / r; x = mx + a / 2 + r * sinf(ang); y = my - b / 2 - r * cosf(ang); return; }
  s -= c;
  if (s < b) { x = mx + w / 2; y = my - b / 2 + s; return; }
  s -= b;
  if (s < c) { ang = s / r; x = mx + a / 2 + r * cosf(ang); y = my + b / 2 + r * sinf(ang); return; }
  s -= c;
  if (s < a) { x = mx + a / 2 - s; y = my + h / 2; return; }
  s -= a;
  if (s < c) { ang = s / r; x = mx - a / 2 - r * sinf(ang); y = my + b / 2 + r * cosf(ang); return; }
  s -= c;
  if (s < b) { x = mx - w / 2; y = my + b / 2 - s; return; }
  s -= b;
  if (s < c) { ang = s / r; x = mx - a / 2 - r * cosf(ang); y = my - b / 2 - r * sinf(ang); return; }
  s -= c;
  x = mx - a / 2 + s; y = my - h / 2;
}

// A bright bead with a fading tail that runs around the ring while it thinks.
static void comet(float t, float size) {
  for (int i = 13; i >= 0; i--) {
    float u = t * 0.42f - i * 0.012f, k = 1 - i / 14.0f;
    int r = (int)((2 + 6 * k) * size + 0.5f);
    if (r < 1) continue;
    uint16_t c = dim565(i ? C_THINK : C_WHITE, 0.25f + 0.75f * k);
    if (gfx->mini) gfx->fillCircle(CX + (int)(210 * sinf(TWO_PI_F * u)), FACE_CY - (int)(210 * cosf(TWO_PI_F * u)), r + 5, c);
    else { float x, y; rimPoint(u, SCREEN_ROUND ? 21 : 14, x, y); gfx->c->fillCircle((int)x, (int)y, r, c); }
  }
}

// While it listens, rings run inwards from the edge. Louder is brighter.
static void ripples(float t, float amount) {
  if (gfx->mini || amount < 0.1f) return;
  for (int i = 0; i < 2; i++) {
    float p = t * 0.7f + i * 0.5f;
    p -= floorf(p);
    uint16_t c = dim565(C_LISTEN, amount * 0.55f * (1 - p));
    if (SCREEN_ROUND) {    gfx->drawCircle(CX, FACE_CY, 206 - (int)(38 * p), c);
    gfx->drawCircle(CX, FACE_CY, 205 - (int)(38 * p), c);
    } else {
    int in = 20 + (int)(30 * p);
    gfx->c->drawRoundRect(in, in, LCD_WIDTH - 2 * in, LCD_HEIGHT - 2 * in, 88 - in, c);
    gfx->c->drawRoundRect(in + 1, in + 1, LCD_WIDTH - 2 * in - 2, LCD_HEIGHT - 2 * in - 2, 87 - in, c);
    }
  }
}

static void sleepZ(int x, int y, int s, uint16_t color) {          // drawn with lines, so it can have any size
  int thick = s > 16 ? 3 : 2;
  thickLine(x, y, x + s, y, thick, color);
  thickLine(x + s, y, x, y + s, thick, color);
  thickLine(x, y + s, x + s, y + s, thick, color);
}

// Draws the face as it is now. `level` is the live loudness, 0..1.
static void rigDraw(float t, float level) {
  const Pose &p = rig.now;
  uint16_t color = rgbOf(p);
  float hear = clamp01(p.hear), talk = clamp01(p.talk), joy = clamp01(p.joy);
  level = clamp01(level);
  ripples(t, hear * (0.45f + 0.55f * level));
  ring(p.sleep > 0.5f ? dim565(color, 0.8f + 0.2f * sinf(t * 1.3f)) : color, (hear + talk) * level);
  if (p.think > 0.05f) comet(t, clamp01(p.think));

  float hop = joy > 0.6f ? 10 * fabsf(sinf(t * 5.2f)) * joy : 0;
  float x = CX + p.headX, y = p.headY + 3 * wave(t, 4) - hop + 4 * hear * level;       // nods a little with your voice
  float blink = p.eyeLine > 2 ? 1.0f : blinkNow(t);

  for (int side = -1; side <= 1; side += 2) {
    float big = 1 + side * p.tilt, closed = side > 0 ? clamp01(p.wink) : 0;
    float h = p.eyeH * big * blink * (1 - closed), line = p.eyeLine;
    float bend = p.eyeCurve - 12 * closed;
    if (h < 4) line = max(line, 4 - h);                            // a closed eye is still a line
    lens(x + side * 82 + p.lookX * (1 + 0.15f * side * (p.lookX > 0 ? 1 : -1)), y + p.eyeY + p.lookY, p.eyeW * (1 + side * p.tilt * 0.5f), h, bend, line, C_WHITE);
  }
  if (joy > 0.2f) for (int side = -1; side <= 1; side += 2)
    gfx->fillEllipse((int)(x + side * 128), (int)(y + 250), (int)(24 * joy), (int)(13 * joy), dim565(C_CHEEK, 0.4f + 0.6f * joy));
  float say = talk * level;
  lens(x + p.mouthX, y + p.mouthY + 6 * say, p.mouthW - 8 * say + 4 * talk * sinf(t * 9) * level, p.mouthH + 38 * say + 14 * hear * level,
       p.mouthCurve * (1 - 0.8f * say), p.mouthLine, color);
  if (p.think > 0.05f) for (int i = 0; i < 3; i++) {               // three beads hop one after another
    float a = t * 6.5f - i * 0.8f, up = max(0.0f, sinf(a));
    gfx->fillCircle((int)x - 38 + i * 38, (int)(y + 314 - 16 * up), max(1, (int)((7 + 3 * up) * clamp01(p.think))), color);
  }
  if (p.sleep > 0.3f) for (int i = 0; i < 3; i++) {                // three Z's rise, grow and fade one after another
    float k = t / 4.5f + i / 3.0f;
    k -= floorf(k);
    float fade = (k < 0.15f ? k / 0.15f : k > 0.6f ? (1 - k) / 0.4f : 1) * clamp01(p.sleep);
    if (fade > 0.12f) sleepZ(CX + 62 + (int)(42 * k + 6 * sinf(k * 7 + i)), 172 - (int)(98 * k), 12 + (int)(18 * k), dim565(C_THINK, fade));
  }
  if (joy > 0.6f && !gfx->mini) {
    static const int spark[4][3] = {{-149, 110, 16}, {157, 130, 12}, {-123, 360, 10}, {139, 350, 14}};
    for (int i = 0; i < 4; i++) {                                  // sparkles twinkle in turn
      float k = fmodf(t * 0.83f + i * 0.25f, 1.0f);
      if (k < 0.5f) sparkle(CX + spark[i][0], spark[i][1] - (int)hop / 2, max(3, (int)(spark[i][2] * sinf(3.1415927f * k * 2) * joy)), C_THINK);
    }
  }
}

// The one call the sketch needs: show this expression now.
static void showFaceNow(Look look, float t, float level, float drowsy = 0) {
  rigStep(poseFor(look, t, drowsy), t);
  rigDraw(t, level);
}
