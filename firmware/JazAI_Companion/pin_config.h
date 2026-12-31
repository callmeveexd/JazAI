#pragma once
// The boards this firmware runs on, their pins and the shape of their screens.
//
//   175   Waveshare ESP32-S3-Touch-AMOLED-1.75C   (round 466 x 466, metal case)
//   206   Waveshare ESP32-S3-Touch-AMOLED-2.06    (watch, 410 x 502, micro SD slot)
//
// One firmware file runs on both: board_detect.h finds out at start-up which board it is on (JAZAI_BOARD 0, the
// default). To force one, build with -DJAZAI_BOARD=175 or 206.
// Pins are taken from Waveshare's own pin_config.h for each board. The plain 1.75 (non-C) uses different pins and is
// not supported.
#ifndef JAZAI_BOARD
#define JAZAI_BOARD 0
#endif
#if JAZAI_BOARD != 0 && JAZAI_BOARD != 175 && JAZAI_BOARD != 206
#error "JAZAI_BOARD must be 0 (find out), 175 (1.75C) or 206 (2.06 watch)"
#endif

// The same on both boards
#define LCD_SDIO0 4
#define LCD_SDIO1 5
#define LCD_SDIO2 6
#define LCD_SDIO3 7
#define LCD_CS    12
// Shared I2C bus (touch, ES8311, ES7210, power chip)
#define IIC_SDA 15
#define IIC_SCL 14
// Audio: ES8311 plays, ES7210 listens, both share these clocks
#define I2S_MCK_IO 16
#define I2S_WS_IO  45
#define PA_PIN     46   // speaker amplifier enable
#define BUTTON_PIN 0    // BOOT button

// What differs
struct BoardDef {
  int id;
  const char *name;         // the board
  const char *device;       // what JazAI calls it
  int width, height, colOffset;
  bool round;
  int lcdSclk, lcdReset;
  int tpInt, tpRst;
  bool cst9217;             // touch: CST9217, otherwise FT3168 or CST820
  int i2sBck, i2sDi, i2sDo; // DI = microphone data into the ESP32, DO = speaker data out
  int pwrButton;            // reads HIGH while the PWR button is held; -1 = none
  bool hasSd;
  int sdClk, sdCmd, sdD0, sdCs;   // sdCs is the card's D3 line: kept high so the card stays in SD mode
};

static const BoardDef BOARD_175 = {175, "Waveshare 1.75C", "JazAI Board", 466, 466, 6, true,
  38, 1, 11, 2, true, 9, 10, 8, -1, false, -1, -1, -1, -1};
static const BoardDef BOARD_206 = {206, "Waveshare 2.06 watch", "JazAI Watch", 410, 502, 22, false,
  11, 8, 38, 9, false, 41, 42, 40, 10, true, 2, 1, 3, 17};

// Set once, before anything uses a pin or the screen (see board_detect.h).
static const BoardDef *board = JAZAI_BOARD == 206 ? &BOARD_206 : &BOARD_175;

#define BOARD_NAME     (board->name)
#define LCD_WIDTH      (board->width)
#define LCD_HEIGHT     (board->height)
#define LCD_COL_OFFSET (board->colOffset)
#define SCREEN_ROUND   (board->round)
#define LCD_SCLK       (board->lcdSclk)
#define LCD_RESET      (board->lcdReset)
#define TP_INT         (board->tpInt)
#define TP_RST         (board->tpRst)
#define TOUCH_CST9217  (board->cst9217)
#define I2S_BCK_IO     (board->i2sBck)
#define I2S_DI_IO      (board->i2sDi)
#define I2S_DO_IO      (board->i2sDo)
#define PWR_BUTTON_PIN (board->pwrButton)
#define HAS_SD         (board->hasSd)
#define SD_CLK_IO      (board->sdClk)
#define SD_CMD_IO      (board->sdCmd)
#define SD_D0_IO       (board->sdD0)
#define SD_CS_IO       (board->sdCs)
