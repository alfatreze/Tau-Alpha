// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#ifndef SCREENS_ENGINE_H
#define SCREENS_ENGINE_H
#include <stdint.h>
/* What the page supplies for one spectrum window: band levels, 256 scope columns {min, max}, the two peaks {R, L} and the statistics block's eight words, all in the hardware's own formats. */
typedef struct { uint8_t level[16]; uint32_t wave[256], peaks, stats[8]; } host_audio_t;
extern host_audio_t host_audio;
extern uint32_t host_now;
void host_window(void);
void host_screen(uint8_t *rgba);
const uint16_t *host_shown(void);
#endif
