// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The player's side of the lyrics meter: the words of the playing track (read once per track, only while the meter is on screen) and the row it asks for. Cold code. */
#include "../cores/lyrics_row.h"
#include "../gfx/gfx.h"
#include "../platform/mmio.h"
#include "../transport/lyrics_load.h"
#include "../transport/mp3play.h"
#define LY_FN P2_COLD_TEXT static __attribute__((unused))
#include "../cores/lyrics_core.h"
#ifndef LY_BUF
#define LY_BUF ((uint8_t *)(uintptr_t)0xA4576000u)          /* the track's words: LY_MAX_BLOB bytes of free PSRAM */
#define LY_AT  ((uint16_t *)(uintptr_t)0xA457A000u)         /* where each line starts */
#endif
static uint32_t ly_gen = 0xFFFFFFFFu, ly_n, ly_flags;
static uint8_t ly_want;
P2_COLD_TEXT void lyrics_service(void)
{
    if (!ly_want) return;
    ly_want = 0;
    const np_info_t *np = mp3play_np();
    if (np->gen == ly_gen) return;
    ly_gen = np->gen; ly_n = 0; ly_flags = 0;
    if (!np->valid) return;
    const uint32_t len = lyrics_load(np->id, LY_BUF, LY_MAX_BLOB, &ly_flags);
    if (len) ly_n = ly_lines(LY_BUF, len, LY_AT, LY_MAX_LINES);
}
P2_COLD_TEXT uint32_t lyrics_row(int32_t row, uint32_t maxw, char *out, uint32_t cap)
{
    const np_info_t *np = mp3play_np();
    ly_want = 1; out[0] = 0;
    if (np->gen != ly_gen) return 0;                                       /* the service has not read this track yet */
    if (!ly_n) {
        const char *s = !np->valid ? "" : row == 0 ? np->title : row == 1 ? np->artist : "";
        uint32_t i = 0; for (; s[i] && i + 1u < cap; i++) out[i] = s[i]; out[i] = 0;
        while (i && gfx_text_width(out) > maxw) out[--i] = 0;
        return gfx_text_width(out) | (row == 0 ? LYR_F_CURRENT : 0u);
    }
    const uint32_t rate = np->rate ? np->rate : 44100u;
    const int timed = (ly_flags & LY_TIMED) != 0u;
    const int32_t cur = timed ? ly_at(LY_BUF, LY_AT, ly_n, (uint32_t)(((uint64_t)np->pos * 1000u) / rate)) : ly_even(ly_n, np->pos / rate, lyrics_secs(np->id));
    const int32_t line = ly_row(LY_BUF, LY_AT, ly_n, cur < 0 ? 0 : cur, row, gfx_text_width, maxw, out, cap);
    if (line < 0) return 0;
    return gfx_text_width(out) | (!timed ? LYR_F_PLAIN : line == cur ? LYR_F_CURRENT : 0u);
}
