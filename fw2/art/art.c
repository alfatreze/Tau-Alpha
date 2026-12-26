// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "art.h"
#include "../gfx/gfx.h"
#include "../platform/mmio.h"
#include "../stream/slot.h"
#include "../cores/artrecolor_core.h"

#define PLANE_Y 400u                       /* 128 rows of index words, below the visible 360 */
#define PROBE_ROW 1022u
#define PROBE_DX 484u                      /* the destination cell: its own, NOT the fence's (1021, 480): the fence would overwrite the sentinel the poll waits on */
#include "../platform/linker_syms.h"
#define TAG_OFF ((uint32_t)(uintptr_t)&_tag_start)
#define TAG_SZ  4096u
#define TAGB    ((const volatile uint8_t *)(uintptr_t)(0xC0000000u + (uint32_t)(uintptr_t)&_tag_start))

uint32_t art_loaded, art_failed, art_last_err, art_ms, art_probe_state, art_clut_start;
static uint8_t probed, swap, clut_start; static uint16_t img_w, img_h;
static ar_t ramp; static uint8_t tint;
void art_tint(const ar_t *a) { tint = a != 0; if (a) ramp = *a; }

/* One known-answer probe settles both unknowns of this bitstream: (1) which half of a mailbox word is the lower-address pixel, (2) whether a palette load starting at index 0 lands entry n in slot n
 * (the registered address) or in slot n + 1 (older bitstreams). The palette entry i holds 0x1000 + i; the source word carries index 5 in its high half and 7 in its low half; one palette blit of one
 * pixel reads the lower-address one: entry 7 = low half first, no skew; 5 = high half first, no skew; 6 = low first with skew; 4 = high first with skew. */
static uint8_t probe_fails;
uint32_t art_probe_raw;
static int probe(void)
{
    const uint32_t src = PROBE_ROW * GFX_STRIDE + GFX_CELL_X, dst = PROBE_ROW * GFX_STRIDE + PROBE_DX;
    const uint32_t sentinel = 0xA5C33C5Au;                    /* neither half can be a palette answer (0x1004..0x1007) */
    uint32_t r = sentinel;
    if (gfx_mb_write(src, (5u << 16) | 7u) || gfx_mb_write(dst, sentinel)) return TIMG_E_MAILBOX;
    gfx_clut_begin(0u);
    for (uint32_t i = 0; i < 256u; i++) gfx_clut_put((uint16_t)(0x1000u + i));
    gfx_cblit_abs(GFX_CELL_X, PROBE_ROW, PROBE_DX, PROBE_ROW, 1u, 1u);
    /* The copy is queued behind whatever the screen drew just before (a track change): reading the destination at a fixed time read it BEFORE the copy landed (the
     * Info row ART ERR 8 on every track here). Poll until the destination differs from the sentinel, about 50 ms at most, and only then judge it. */
    const uint32_t t0 = cycles();
    do {
        const uint32_t t = cycles(); while ((uint32_t)(cycles() - t) < 512u) { }
        if (gfx_mb_read(dst, &r)) return TIMG_E_MAILBOX;
        if (r != sentinel) break;
    } while ((uint32_t)(cycles() - t0) < CLK_HZ / 20u);
    art_probe_raw = r;
    uint32_t px;                                               /* the half that changed holds the pixel, the other keeps the sentinel */
    if ((r & 0xFFFFu) != (sentinel & 0xFFFFu)) px = r & 0xFFFFu;
    else if ((r >> 16) != (sentinel >> 16)) px = r >> 16;
    else return TIMG_E_PROBE;
    if (px == 0x1007u) { swap = 0; clut_start = 0; }
    else if (px == 0x1005u) { swap = 1; clut_start = 0; }
    else if (px == 0x1006u) { swap = 0; clut_start = 255; }
    else if (px == 0x1004u) { swap = 1; clut_start = 255; }
    else return TIMG_E_PROBE;
    art_clut_start = clut_start;
    return 0;
}

/* the tiny cover: 42 x 42 finished colours in the stash (tools/sdram_map.json) */
#define TINY_Y 810u
uint32_t art_key;
void art_key_set(uint32_t k) { art_key = k; }
typedef struct { uint16_t lut[256], r[ART_TINY], g[ART_TINY], b[ART_TINY]; uint32_t x0, y0; } tiny_t;       /* on art_load's stack */
static void tiny_begin(tiny_t *t, uint32_t w, uint32_t h)
{
    for (uint32_t i = 0; i < ART_TINY; i++) t->r[i] = t->g[i] = t->b[i] = 0;
    t->x0 = w < 128u ? (128u - w) / 2u : 0u; t->y0 = h < 128u ? (128u - h) / 2u : 0u;
    gfx_rect_stash(0u, TINY_Y, ART_TINY, ART_TINY, 0u);
}
static void tiny_row(tiny_t *t, uint32_t y)                    /* three rows are in: one row of averages */
{
    uint32_t prev = 0;
    for (uint32_t i = 0; i < ART_TINY; i++) {
        const uint32_t c = (uint32_t)(t->r[i] / 9u) << 11 | (uint32_t)(t->g[i] / 9u) << 5 | t->b[i] / 9u;
        t->r[i] = t->g[i] = t->b[i] = 0;
        if (i & 1u) (void)gfx_mb_write((TINY_Y + y) * GFX_STRIDE + (i & ~1u), timg_pair(prev, c, swap)); else prev = c;
    }
}
static void tiny_end(tiny_t *t, uint32_t row, uint32_t last)   /* a cover row is in: the third of its group, or the cover's last, writes the group */
{
    const uint32_t r = row + t->y0;
    if (r && r <= 126u && (last || r % 3u == 0u)) tiny_row(t, (r - 1u) / 3u);
}
static inline void tiny_px(tiny_t *t, uint32_t col, uint32_t row, uint32_t idx)      /* the cover's pixels in order; the outer pixel of the 128 is left out (126 = 3 x 42) */
{
    const uint32_t x = col + t->x0 - 1u, y = row + t->y0 - 1u;
    if (y >= 126u) return;
    if (x < 126u) { const uint32_t c = t->lut[idx], i = x / 3u;
        t->r[i] = (uint16_t)(t->r[i] + (c >> 11)); t->g[i] = (uint16_t)(t->g[i] + ((c >> 5) & 63u)); t->b[i] = (uint16_t)(t->b[i] + (c & 31u)); }
}
void art_tiny_draw(uint32_t dx, uint32_t dy) { gfx_blit_stash(0u, TINY_Y, dx, dy, ART_TINY, ART_TINY); }

int art_load(const char *path)
{
    tiny_t tn;
    art_key = 0;
    const uint32_t t0 = cycles();
    int e = 0;
    if (!probed) {
        if (probe_fails >= 3u) { e = TIMG_E_ENGINE; goto fail; }      /* a bitstream that cannot do it costs three probes, not one per track */
        e = probe(); if (e) { probe_fails++; goto fail; }
        probed = 1; probe_fails = 0; art_probe_state = 1;
    }
    if (!slot_open_path(ART_SLOT, path)) { e = TIMG_E_OPEN; goto fail; }
    timg_hdr_t h;
    if (!slot_read_blocking(ART_SLOT, 0u, TAG_OFF, TIMG_HDR_BYTES, CLK_HZ * 2u)) { e = TIMG_E_READ; goto fail; }
    uint8_t hb[16]; for (uint32_t i = 0; i < 16u; i++) hb[i] = TAGB[i];
    e = timg_parse(hb, &h); if (e) goto fail;
    if (!slot_read_blocking(ART_SLOT, TIMG_HDR_BYTES, TAG_OFF, TIMG_CLUT_BYTES, CLK_HZ * 2u)) { e = TIMG_E_READ; goto fail; }
    if (tint)                                                  /* a theme that redraws covers changes the 256 palette entries, nothing else */
        { ar_begin(&ramp); for (uint32_t i = 0; i < 256u; i++) ar_see(&ramp, (uint16_t)(TAGB[2u * i] | ((uint32_t)TAGB[2u * i + 1u] << 8))); }
    gfx_clut_begin(clut_start);
    for (uint32_t i = 0; i < 256u; i++) { const uint16_t c = (uint16_t)(TAGB[2u * i] | ((uint32_t)TAGB[2u * i + 1u] << 8)); tn.lut[i] = tint ? ar_map(&ramp, c) : c; gfx_clut_put(tn.lut[i]); }
    tiny_begin(&tn, h.w, h.h); gfx_fence();
    const uint32_t total = (uint32_t)h.w * h.h;
    uint32_t pos = 0, col = 0, row = 0, pend = 0;
    while (pos < total) {
        uint32_t n = total - pos; if (n > TAG_SZ) n = TAG_SZ;
        if (!slot_read_blocking(ART_SLOT, TIMG_HDR_BYTES + TIMG_CLUT_BYTES + pos, TAG_OFF, n, CLK_HZ * 2u)) { e = TIMG_E_READ; goto fail; }
        for (uint32_t i = 0; i < n; i++) {
            const uint32_t b = TAGB[i];
            tiny_px(&tn, col, row, b);
            if (!(col & 1u)) pend = b;
            if ((col & 1u) || col + 1u == h.w) {
                uint32_t w32 = (col & 1u) ? timg_pair(pend, b, swap) : timg_pair(pend, 0u, swap);
                if (gfx_mb_write((PLANE_Y + row) * GFX_STRIDE + (col & ~1u), w32)) { e = TIMG_E_READ; goto fail; }
            }
            if (++col == h.w) { tiny_end(&tn, row, row + 1u == h.h); col = 0u; row++; }
        }
        pos += n;
    }
    img_w = h.w; img_h = h.h;
    art_ms = (cycles() - t0) / (CLK_HZ / 1000u); art_loaded++; art_last_err = 0;
    return TIMG_OK;
fail:
    art_failed++; art_last_err = (uint32_t)e;
    return e;
}

void art_draw(uint32_t dx, uint32_t dy)
{
    const uint32_t cw = img_w < 128u ? img_w : 128u, ch = img_h < 128u ? img_h : 128u;
    const uint32_t ox = dx + (128u - cw) / 2u, oy = dy + (128u - ch) / 2u;
    for (uint32_t x = 0; x < cw; x += 120u) {                  /* one palette blit is at most 127 pixels wide */
        const uint32_t w = cw - x < 120u ? cw - x : 120u;
        gfx_cblit(x, PLANE_Y, ox + x, oy, w, ch);
    }
}

/* ---- rounded corners and the fade (Now Playing) -------------------------------------------------------------------------------------------------------------------------
 * The corner cut is made of the screen colour: whole pixels outside the circle are filled with rectangles (one run per row and corner), the pixels the circle's edge crosses are blended with a strip of
 * the screen colour kept at stash row 528 (the blend weight is uniform per command and read when the command executes, so the edge pixels are issued level by level: 8 levels, one fence each).
 * The weight of the screen colour for a pixel is how far its centre lies outside the circle, over one pixel: clamp(d - R + 1/2, 0, 1). Integer only (no soft float on this core). */
#define STG_X 136u                         /* the staged copy: the plane's rows, the columns right of the plane (128 wide) */
#define BGPX_Y 528u
static uint32_t isqrt32(uint32_t v) { uint32_t r = 0, b = 1u << 30; while (b > v) b >>= 2; while (b) { if (v >= r + b) { v -= r + b; r = (r >> 1) + b; } else r >>= 1; b >>= 2; } return r; }
#if P2_WIDE
#define ART_S_MAX 256u
#define BIG_X 640u                         /* the staged copy of a larger cover: columns no handheld picture and no older stash user has */
#else
#define ART_S_MAX 128u
#endif
#define ART_RMAX (ART_R * ART_S_MAX / 128u)
static uint32_t corner_bg(uint32_t px, uint32_t py, uint32_t rad)             /* 0..256: the screen colour's weight at pixel (px, py) of the top-left corner square */
{
    const int32_t u = (int32_t)(2u * rad - 2u * px - 1u), v = (int32_t)(2u * rad - 2u * py - 1u);
    const int32_t s = (int32_t)isqrt32((uint32_t)(u * u + v * v) << 12);     /* 64 * sqrt(d2), d2 in half-pixels squared */
    const int32_t w = 2 * s - (int32_t)(256u * rad) + 128;
    return w < 0 ? 0u : w > 256 ? 256u : (uint32_t)w;
}
static void round_box(uint32_t ox, uint32_t oy, uint32_t sz, uint16_t bg, int stash)
{
    const uint32_t rad = ART_R * sz / 128u, e = sz - 1u;
    const int aa = gfx_blend_ready();
    const uint32_t full = aa ? 256u : 128u;                      /* without a blend, a pixel is cut when more than half of it is outside */
    uint8_t xo[ART_RMAX];
    for (uint32_t py = 0; py < rad; py++) {
        uint32_t n = 0; while (n < rad && corner_bg(n, py, rad) >= full) n++;
        xo[py] = (uint8_t)n;
        if (!n) continue;
        gfx_rect_stash(ox, oy + py, n, 1, bg); gfx_rect_stash(ox + sz - n, oy + py, n, 1, bg);
        gfx_rect_stash(ox, oy + e - py, n, 1, bg); gfx_rect_stash(ox + sz - n, oy + e - py, n, 1, bg);
    }
    if (!aa) return;
    gfx_rect_stash(0u, BGPX_Y, 4u, 1u, bg);
    for (uint32_t lvl = 0; lvl < 8u; lvl++) {
        int any = 0;
        for (uint32_t py = 0; py < rad; py++)
            for (uint32_t px = xo[py]; px < rad; px++) {
                const uint32_t w = corner_bg(px, py, rad);
                if (!w) break;
                if (w >= 256u || (w >> 5) != lvl) continue;
                if (!any) { any = 1; gfx_blend_on(16u + 32u * lvl); }
                const uint32_t x0 = ox + px, x1 = ox + e - px, y0 = oy + py, y1 = oy + e - py;
                if (stash) { gfx_blend_blit_stash(0u, BGPX_Y, x0, y0, 1u, 1u); gfx_blend_blit_stash(0u, BGPX_Y, x1, y0, 1u, 1u); gfx_blend_blit_stash(0u, BGPX_Y, x0, y1, 1u, 1u); gfx_blend_blit_stash(0u, BGPX_Y, x1, y1, 1u, 1u); }
                else { gfx_blend_blit(0u, BGPX_Y, x0, y0, 1u, 1u); gfx_blend_blit(0u, BGPX_Y, x1, y0, 1u, 1u); gfx_blend_blit(0u, BGPX_Y, x0, y1, 1u, 1u); gfx_blend_blit(0u, BGPX_Y, x1, y1, 1u, 1u); }
            }
        if (any) gfx_blend_off();
    }
}
static uint16_t stg_s = 128u;              /* the side of the staged picture */
void art_round(uint32_t dx, uint32_t dy, uint32_t s, uint16_t bg) { round_box(dx, dy, s, bg, 0); }
int art_stage(uint32_t s, uint16_t fill, uint16_t bg)
{
    if (!gfx_blend_ready()) return 0;
    stg_s = (uint16_t)s;
    const uint32_t cw = img_w < 128u ? img_w : 128u, ch = img_h < 128u ? img_h : 128u;
    const uint32_t ox = (128u - cw) / 2u, oy = (128u - ch) / 2u;
    gfx_rect_stash(STG_X, PLANE_Y, 128u, 128u, fill);
    for (uint32_t x = 0; x < cw; x += 120u) {
        const uint32_t w = cw - x < 120u ? cw - x : 120u;
        gfx_cblit_abs(x, PLANE_Y, STG_X + ox + x, PLANE_Y + oy, w, ch);
    }
#if P2_WIDE
    if (s != 128u) {                                       /* scaled piece by piece (an output row of the engine is at most 127 pixels), then rounded at its own size */
        const uint32_t n = s == 192u ? 64u : 32u, m = s == 192u ? 96u : 64u;
        for (uint32_t y = 0; y < 128u / n; y++) for (uint32_t x = 0; x < 128u / n; x++)
            gfx_sblit_abs(STG_X + x * n, PLANE_Y + y * n, BIG_X + x * m, PLANE_Y + y * m, n, n, s == 192u ? 1u : 2u);
        round_box(BIG_X, PLANE_Y, s, bg, 1);
        return 1;
    }
#endif
    round_box(STG_X, PLANE_Y, 128u, bg, 1);
    return 1;
}
void art_fade_step(uint32_t dx, uint32_t dy, uint32_t a)
{
#if P2_WIDE
    const uint32_t sx = stg_s == 128u ? STG_X : BIG_X;
#else
    const uint32_t sx = STG_X;
#endif
    if (a >= 256u) { gfx_blit_stash(sx, PLANE_Y, dx, dy, stg_s, stg_s); return; }
    gfx_blend_on(a);
    for (uint32_t x = 0; x < stg_s; x += 112u)             /* gfx_blend_blit repeats its source past 112 columns (a strip blended across a wide box): the cover is two pieces or three */
        gfx_blend_blit(sx + x, PLANE_Y, dx + x, dy, stg_s - x < 112u ? stg_s - x : 112u, stg_s);
    gfx_blend_off();
}
