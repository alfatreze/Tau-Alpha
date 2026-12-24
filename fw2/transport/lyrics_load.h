// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* What ui/lyrics_host.c needs from the card: a track's words and its length (the library and the slot driver stay below the ui). */
#ifndef LYRICS_LOAD_H
#define LYRICS_LOAD_H
#include <stdint.h>
uint32_t lyrics_load(uint32_t id, uint8_t *dst, uint32_t cap, uint32_t *flags);     /* -> length, 0 = none; stops the music stream's read first */
uint32_t lyrics_secs(uint32_t id);
uint32_t lang_load(const char *name, uint8_t *dst, uint32_t cap);   /* ui/lang.c's file, the same way */
#endif
