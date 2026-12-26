// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* LYRICS (meters/lyrics/meter.json): the words of the playing track, the line being sung in the accent colour and kept in the middle. A PACK-ONLY meter: this file is compiled into its pack
 * (fw2/ui/meter_pack_lyrics.c, with P2_PACK), never into the firmware. The player does the reading, timing and wrapping (cores/lyrics_row.h)
 * the meter asks for one screen row at a time and draws only the rows that changed.
 * Words without times move with the track and are shown in the plain text colour; a track without words shows its title and artist. */
#pragma GCC optimize ("Os")
#include "meter.h"
#include "theme.h"
#include "../gfx/gfx.h"
#include "../cores/lyrics_row.h"
#include "../generated/meter_presets.h"
#define LYR_ROWS 20u                                        /* the most rows a box holds */
#define LYR_H 20u                                           /* a row: the 16 px font and a gap */
typedef struct { uint8_t align; } lyr_cfg_t;
static lyr_cfg_t cfg;
/* lyr_load: the live parameters (the manifest's order) into the working configuration; the pack calls it each tick with the host's table. */
static void lyr_load(const uint16_t *v) { cfg.align = (uint8_t)v[MPP_LYR_ALIGN]; }
#ifdef P2_PACK
static uint32_t drawn[LYR_ROWS];                            /* what each row shows: a hash of its words and colour */
static void lyr_tick(const mtr_in_t *in)
{
    uint32_t rows = in->h / LYR_H;
    if (rows > LYR_ROWS) rows = LYR_ROWS;
    if (!rows || in->w < 32u) return;
    const uint32_t mid = (rows - 1u) / 2u, top = in->y + (in->h - rows * LYR_H) / 2u;
    if (in->force) { gfx_rect(in->x, in->y, in->w, in->h, in->bg); for (uint32_t i = 0; i < LYR_ROWS; i++) drawn[i] = 0; }
    for (uint32_t i = 0; i < rows; i++) {
        char t[128];                                       /* a docked row is 612 px: about 75 letters, or 38 CJK characters of three bytes */
        t[0] = 0;
        const uint32_t r = lyrics_row((int32_t)i - (int32_t)mid, in->w - 28u, t, sizeof t);   /* 16: gfx drops a glyph that starts in the last 16 px; 12: the marker's room */
        const uint16_t col = (r & (LYR_F_CURRENT | LYR_F_PLAIN)) ? UI_WHITE : UI_DIM;     /* the sung line is text with an accent marker: no accent has to read as text */
        uint32_t h = 2166136261u ^ col ^ ((uint32_t)cfg.align << 20) ^ ((r & LYR_F_CURRENT) << 8) ^ ((uint32_t)UI_ACCENT << 1);
        for (uint32_t k = 0; t[k]; k++) h = (h ^ (uint8_t)t[k]) * 16777619u;
        if (!t[0]) h = 0;
        if (h == drawn[i]) continue;
        drawn[i] = h;
        const uint32_t y = top + i * LYR_H, wd = r & 0xFFFFu;
        gfx_rect(in->x, y, in->w, LYR_H, in->bg);
        if (!t[0]) continue;
        const uint32_t x = in->x + (cfg.align || wd + 28u > in->w ? 14u : (in->w - wd) / 2u);
        if (r & LYR_F_CURRENT) for (uint32_t k = 0; k < 5u; k++) gfx_rect(x - 12u + k, y + LYR_H / 2u - 4u + k, 1u, 9u - 2u * k, UI_ACCENT);      /* a small pointer at the line being sung */
        (void)gfx_text(x, y + (LYR_H - 16u) / 2u, t, col, in->bg);
    }
}
#endif
