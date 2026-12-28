#pragma once
// Settings you may want to change. Everything else (Wi-Fi, PC address, pairing token)
// is stored on the board itself, so you do not need to edit this file to set up.

#if JAZAI_BOARD == 206
#define DEVICE_NAME      "JazAI Watch"
#else
#define DEVICE_NAME      "JazAI Board"
#endif
#define SERVER_PORT      3920          // JazAI companion link port

#define SPEAKER_VOLUME   80            // 0 - 100
#define MIC_GAIN         GAIN_24DB     // GAIN_0DB ... GAIN_37_5DB (see es7210.h)
#define MIC_CHANNEL      0             // 0 = left microphone, 1 = right, 2 = both averaged

// Ending a request by itself: stop after this much quiet once you have spoken.
#define VAD_START_RMS    450           // louder than this counts as speech
#define VAD_END_RMS      260           // quieter than this counts as quiet
#define SILENCE_END_MS   1300
#define NO_SPEECH_MS     8000          // give up if nothing is said
#define MAX_LISTEN_MS    20000         // the PC accepts at most 30 s

#define BRIGHTNESS_DEFAULT 70          // percent, 10 - 100 (you can change it on the settings page); the idle screen uses a fifth of it
#define IDLE_DIM_MS       45000        // then the idle screen shows (the face gets drowsy in the last DROWSY_MS before it)
#define DROWSY_MS         8000
#define IDLE_SCREEN_DEFAULT IDLE_DREAM // IDLE_DREAM, IDLE_ORBIT, IDLE_CLOCK or IDLE_OFF (you can change it on the settings page)
#define BATTERY_OFF_MS    180000       // on battery the screen goes dark this long after the last touch
#define SAVER_DEFAULT     SAVER_AUTO   // battery saver: SAVER_AUTO (only on battery), SAVER_ON or SAVER_OFF
#define SAVER_DIM_MS      20000        // the same two times while the battery saver is working
#define SAVER_OFF_MS      60000
#define SETTINGS_CLOSE_MS 120000       // the settings page closes by itself after this long without a touch
#define REMINDER_SHOW_MS  30000        // how long the reminder bell stays up (press BOOT to put it away)
#define HAPPY_SHOW_MS     2600         // how long the happy face stays after you say thanks

// Networks and touch
#define LINK_DEAD_MS      45000        // the PC sends something at least every 20 s: after this long without a word the connection is dead
#define PORTAL_CLOSE_MS   600000       // the setup page, opened from the settings page, gives up after this long with nobody joined
#define FALLBACK_AFTER_MS 30000        // in Automatic, move to the next saved network after this long without reaching the PC
#define TOUCH_MIRROR_X    true         // if taps land mirrored left-right or up-down on your board, flip these
#define TOUCH_MIRROR_Y    true

// The home screen a new board starts with: LAYOUT_FACE, LAYOUT_CLOCK, LAYOUT_STATUS or LAYOUT_WORDS (you can swipe)
#if JAZAI_BOARD == 206
#define LAYOUT_DEFAULT LAYOUT_CLOCK
#else
#define LAYOUT_DEFAULT LAYOUT_FACE
#endif
