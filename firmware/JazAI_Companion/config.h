#pragma once
// Settings you may want to change. Everything else (Wi-Fi, PC address, pairing token)
// is stored on the board itself, so you do not need to edit this file to set up.

#define DEVICE_NAME      "JazAI Board"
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

#define BRIGHTNESS_ACTIVE 170          // 0 - 255
#define BRIGHTNESS_DIM    25           // after IDLE_DIM_MS with nothing happening (saves the AMOLED)
#define IDLE_DIM_MS       45000
