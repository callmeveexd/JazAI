#pragma once
// Pins for the Waveshare ESP32-S3-Touch-AMOLED-1.75C, taken from Waveshare's own
// board_config/pin_config.h for that board. The plain 1.75 (non-C) uses different pins.

#define LCD_SDIO0 4
#define LCD_SDIO1 5
#define LCD_SDIO2 6
#define LCD_SDIO3 7
#define LCD_SCLK  38
#define LCD_RESET 1
#define LCD_CS    12
#define LCD_WIDTH 466
#define LCD_HEIGHT 466

// Shared I2C bus (touch, ES8311, ES7210, power chip)
#define IIC_SDA 15
#define IIC_SCL 14

// Audio: ES8311 plays, ES7210 listens, both share these clocks
#define I2S_MCK_IO 16
#define I2S_BCK_IO 9
#define I2S_WS_IO  45
#define I2S_DI_IO  10   // microphone data into the ESP32
#define I2S_DO_IO  8    // speaker data out of the ESP32
#define PA_PIN     46   // speaker amplifier enable

#define BUTTON_PIN 0    // BOOT button
