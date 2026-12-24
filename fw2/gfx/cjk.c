// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "cjk.h"
#include "gfx.h"
#include "../platform/mmio.h"
#define GP_FN static __attribute__((unused)) P2_COLD_TEXT
#include "../cores/glyphpack_core.h"
#include "../generated/lang_names.h"
#ifndef CJK_CACHE_AT
#define CJK_CACHE_AT 0xA457C000u              /* which character each off-screen cell holds: free PSRAM, not the heap */
#endif
#define CACHE ((gc_t *)(uintptr_t)CJK_CACHE_AT)
static gp_t pack, names;                      /* the loaded language file's glyphs, and the built-in ones for the languages' own names */
static uint8_t cached;                        /* the cache of drawn glyphs has been cleared once */
static uint8_t order;                         /* 0 not probed, 1 the low half of a mailbox word is the lower pixel, 2 the high half is */

P2_COLD_TEXT int cjk_open(const uint8_t *p, uint32_t len)
{
    gc_clear(CACHE); cached = 1u;
    pack.count = 0;
    return p && gp_open(&pack, p, len);
}
/* the glyph of `cp` and the pack it came from, or 0: the loaded language first, then the built-in names */
P2_COLD_TEXT static const uint8_t *find(uint32_t cp, const gp_t **from)
{
    if (!cached) { gc_clear(CACHE); cached = 1u; }
    if (!names.count) (void)gp_open(&names, lang_names_pack, sizeof lang_names_pack);
    const uint8_t *cell = pack.count ? gp_find(&pack, cp) : 0;
    *from = &pack;
    if (!cell && names.count) { cell = gp_find(&names, cp); *from = &names; }
    return cell;
}
/* one known word written and copied by the engine tells which half is the left pixel (the same probe as the Chladni meter's) */
P2_COLD_TEXT static void probe(void)
{
    uint32_t x, y, r = 0;
    gc_slot_xy(0u, &x, &y);
    order = 1u;
    if (gfx_mb_write(y * GFX_STRIDE + x, 0xF80007E0u)) return;
    gfx_fence();
    gfx_blit_abs(x, y, x + 2u, y, 1u, 1u);
    gfx_fence();
    if (!gfx_mb_read(y * GFX_STRIDE + x + 2u, &r) && (r >> 16) == 0xF800u) order = 2u;       /* the left pixel came from the high half */
}
/* the glyph's 256 palette indices into its cell, two pixels a write */
P2_COLD_TEXT static void upload(uint32_t x, uint32_t y, const gp_t *from, const uint8_t *cell)
{
    uint8_t idx[GP_CELL * GP_CELL];
    gp_expand(from, cell, idx);
    for (uint32_t r = 0; r < GP_CELL; r++)
        for (uint32_t c = 0; c < GP_CELL; c += 2u) {
            const uint32_t a = idx[r * GP_CELL + c], b = idx[r * GP_CELL + c + 1u];
            (void)gfx_mb_write((y + r) * GFX_STRIDE + x + c, order == 2u ? a << 16 | b : b << 16 | a);
        }
}
/* the built-in font's glyph for a Latin-1 character, or 0: the control ranges have none */
P2_COLD_TEXT static int latin(uint32_t cp) { return (cp >= 0x20u && cp < 0x7Fu) || (cp >= 0xA0u && cp <= 0xFFu); }
P2_COLD_TEXT uint32_t cjk_width(const char *s)
{
    uint32_t w = 0, cp;
    while ((cp = gp_utf8(&s)) != 0u) {
        char one[2] = { latin(cp) ? (char)cp : '?', 0 };
        const gp_t *from;
        w += !latin(cp) && find(cp, &from) ? GP_CELL : gfx_text_width(one);
    }
    return w;
}
P2_COLD_TEXT uint32_t cjk_text(uint32_t x, uint32_t y, const char *s, uint16_t fg, uint16_t bg)
{
    if (y + GP_CELL > GFX_H) return x;
    int coloured = 0;
    uint32_t cp;
    while ((cp = gp_utf8(&s)) != 0u) {
        const gp_t *from = 0;
        const uint8_t *cell = latin(cp) ? 0 : find(cp, &from);
        if (!cell) {                                          /* the built-in font, or '?' */
            const char one[2] = { latin(cp) ? (char)cp : '?', 0 };
            if (x + GP_CELL > GFX_W) break;
            x = gfx_text(x, y, one, fg, bg);
            continue;
        }
        if (x + GP_CELL > GFX_W) break;
        if (!order) probe();
        int fill, evicted;
        uint32_t cx, cy;
        gc_slot_xy(gc_get(CACHE, cp, &fill, &evicted), &cx, &cy);
        if (fill) {
            if (evicted) gfx_fence();                         /* queued copies may still read the cell */
            upload(cx, cy, from, cell);
        }
        if (!coloured) { uint16_t pal[16]; gp_ramp(fg, bg, pal); gfx_clut_load(0u, pal, 16u); coloured = 1; }     /* the palette is shared: loaded again for every string */
        gfx_cblit_stash(cx, cy, x, y, GP_CELL, GP_CELL);
        x += GP_CELL;
    }
    return x;
}
