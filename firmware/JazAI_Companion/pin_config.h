#pragma once
// Which board this firmware is built for, its pins and the shape of its screen.
//
//   JAZAI_BOARD 175   Waveshare ESP32-S3-Touch-AMOLED-1.75C   (round 466 x 466, metal case)   the default
//   JAZAI_BOARD 206   Waveshare ESP32-S3-Touch-AMOLED-2.06    (watch, 410 x 502, micro SD slot)
//
// To build for the watch, pass  -DJAZAI_BOARD=206  (the build workflow and the DevTool do this), or change the
// number below when you build in the Arduino IDE. Pins are taken from Waveshare's own pin_config.h for each board.
// The plain 1.75 (non-C) uses different pins and is not supported.
#ifndef JAZAI_BOARD
#define JAZAI_BOARD 175
#endif

#if JAZAI_BOARD == 175
#define BOARD_NAME "Waveshare 1.75C"
#define LCD_SDIO0 4
#define LCD_SDIO1 5
#define LCD_SDIO2 6
#define LCD_SDIO3 7
#define LCD_SCLK  38
#define LCD_RESET 1
#define LCD_CS    12
#define LCD_WIDTH 466
#define LCD_HEIGHT 466
#define LCD_COL_OFFSET 6
#define SCREEN_ROUND 1

// Shared I2C bus (touch, ES8311, ES7210, power chip)
#define IIC_SDA 15
#define IIC_SCL 14
#define TP_INT 11      // touch controller (CST9217), from Waveshare's board_config for the 1.75C
#define TP_RST 2
#define TOUCH_CST9217 1

// Audio: ES8311 plays, ES7210 listens, both share these clocks
#define I2S_MCK_IO 16
#define I2S_BCK_IO 9
#define I2S_WS_IO  45
#define I2S_DI_IO  10   // microphone data into the ESP32
#define I2S_DO_IO  8    // speaker data out of the ESP32
#define PA_PIN     46   // speaker amplifier enable

#define BUTTON_PIN 0    // BOOT button
#define HAS_SD 0        // this board has no card slot

#elif JAZAI_BOARD == 206
#define BOARD_NAME "Waveshare 2.06 watch"
#define LCD_SDIO0 4
#define LCD_SDIO1 5
#define LCD_SDIO2 6
#define LCD_SDIO3 7
#define LCD_SCLK  11
#define LCD_RESET 8
#define LCD_CS    12
#define LCD_WIDTH 410
#define LCD_HEIGHT 502
#define LCD_COL_OFFSET 22
#define SCREEN_ROUND 0

#define IIC_SDA 15
#define IIC_SCL 14
#define TP_INT 38      // FT3168/FT6146 (0x38) on some watches, CST820 (0x15) on others: touch.h finds out which
#define TP_RST 9
#define TOUCH_CST9217 0

#define I2S_MCK_IO 16
#define I2S_BCK_IO 41
#define I2S_WS_IO  45
#define I2S_DI_IO  42
#define I2S_DO_IO  40
#define PA_PIN     46

#define BUTTON_PIN 0    // BOOT button
#define PWR_BUTTON_PIN 10   // reads HIGH while the PWR button is held
#define HAS_SD 1
#define SD_CLK_IO 2
#define SD_CMD_IO 1
#define SD_D0_IO  3
#define SD_CS_IO  17    // the card's D3 line: kept high so the card stays in SD mode

#else
#error "JAZAI_BOARD must be 175 (1.75C) or 206 (2.06 watch)"
#endif
