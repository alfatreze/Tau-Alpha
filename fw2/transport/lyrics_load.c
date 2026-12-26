// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "lyrics_load.h"
#include "mp3play.h"
#include "../platform/mmio.h"
#include "../stream/library.h"
P2_COLD_TEXT uint32_t lyrics_load(uint32_t id, uint8_t *dst, uint32_t cap, uint32_t *flags)
{
    mp3play_io_quiesce();                                                  /* the card read shares the slot driver with the music stream */
    return library_lyrics(id, dst, cap, flags);
}
P2_COLD_TEXT uint32_t lyrics_secs(uint32_t id) { return library_secs(id); }
P2_COLD_TEXT uint32_t lang_load(const char *name, uint8_t *dst, uint32_t cap)
{
    mp3play_io_quiesce();
    return library_lang(name, dst, cap);
}
