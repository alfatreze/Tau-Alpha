// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "meterlist_thumb.h"
#include "../gfx/gfx.h"
#include "theme.h"
#include "../cores/ramp_core.h"
#include "../generated/meter_registry.h"
#include "../generated/meter_thumbs.h"
#include "meter.h"
#include "meters_toc.h"

/* The METER list previews: each meter's 56x32 picture (meters/<key>/thumb.json) as an index plane in the off-screen stash, built once from its run-length stream (one rectangle per run), then drawn with the
 * palette blit through that meter's own 8-colour table, whose entries follow the active theme (a role, or a ramp between two roles; a fixed colour where the manifest gives none). Cold code. */
#define THUMB_PLANE_Y 740u                       /* stash rows 740..771: the meters side by side from x = 0 (5 x 56 columns); the art plane is at 400, the icons at 560, the scope strip at 600, Chladni at 984 */
/* the list shows seven rows and the grid nine tiles: a preview needs a place in the stash only while it is on screen. Two rows of seven places (stash rows 740 and 772) */
#define THUMB_SLOTS 14u
#define SL_X(sl) ((sl) % 7u * MTH_W)
#define SL_Y(sl) (THUMB_PLANE_Y + (sl) / 7u * MTH_H)
#define BIG_X 100u                               /* the picture in finished colours, for the engine's 2x copy: stash rows 810..841, right of the tiny cover */
#define BIG_Y 810u
static uint8_t built_row[THUMB_SLOTS] = { 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255 }, built_next;     /* the TOC row whose picture each stash place holds (255 none) */
static void run_out(uint32_t sl, uint32_t *x, uint32_t *y, uint32_t byte)      /* one run of the stream: `run` pixels of palette index byte >> 5, wrapped at the row end, one rectangle each */
{
    uint32_t run = (byte & 31u) + 1u; const uint16_t idx = (uint16_t)(byte >> 5);
    while (run) { const uint32_t n = run < MTH_W - *x ? run : MTH_W - *x; gfx_rect_stash(SL_X(sl) + *x, SL_Y(sl) + *y, n, 1, idx); run -= n; *x += n; if (*x == MTH_W) { *x = 0; (*y)++; } }
}
static uint32_t build(uint32_t m)                  /* row m's picture into a stash place (the next one round robin when it has none); returns the place */
{
    uint32_t x = 0, y = 0;
    for (uint32_t i = 0; i < THUMB_SLOTS; i++) if (built_row[i] == m) return i;
    const uint32_t sl = built_next++ % THUMB_SLOTS;
    if (meters_is_builtin(m)) for (uint32_t i = mth_off[0]; i < mth_off[1]; i++) run_out(sl, &x, &y, mth_rle[i]);
    else for (uint32_t i = 0, n = meters_thumb_len(m); i < n; i++) { uint8_t v; if (!meters_thumb_rle(m, i, &v)) break; run_out(sl, &x, &y, v); }       /* a pack meter: its stream is in its TOC row's preview block */
    built_row[sl] = (uint8_t)m;
    return sl;
}
static uint16_t colour(uint16_t fixed, uint32_t a, uint32_t b, uint32_t t, uint32_t n)
{
    return a == 255u ? fixed : n ? rc_ramp(th_role[a], th_role[b], t, n) : th_role[a];
}
static uint32_t picture(uint32_t m)              /* row m's plane and palette are ready; returns the plane's place */
{
    const uint32_t sl = build(m);
    gfx_clut_begin(0);
    for (uint32_t c = 0; c < 8u; c++) {
        uint16_t fixed = 0; uint8_t a = 255, b = 0, t = 0, n = 0;
        if (meters_is_builtin(m)) { const mth_col_t *e = &mth_pal[0][c]; fixed = e->fixed; a = e->a; b = e->b; t = e->t; n = e->n; }
        else (void)meters_thumb_col(m, c, &fixed, &a, &b, &t, &n);
        gfx_clut_put(colour(fixed, a, b, t, n));
    }
    return sl;
}
void meter_thumb_draw(uint32_t m, uint32_t x, uint32_t y)
{
    if (!meters_present(m)) return;
    const uint32_t sl = picture(m);
    gfx_cblit(SL_X(sl), SL_Y(sl), x, y, MTH_W, MTH_H);
}
void meter_thumb_draw_big(uint32_t m, uint32_t x, uint32_t y)        /* 112 x 64 */
{
    if (!meters_present(m)) return;
    const uint32_t sl = picture(m);
    gfx_cblit_abs(SL_X(sl), SL_Y(sl), BIG_X, BIG_Y, MTH_W, MTH_H);
    gfx_sblit(BIG_X, BIG_Y, x, y, MTH_W, MTH_H, 2u);
}
